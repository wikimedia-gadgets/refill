#!/bin/bash
# Saves diagnostics for a hung ReFill worker, restarts the worker, and checks that it responds.
#
# Usage, on a Toolforge bastion:
#   become novem-test
#   bash scripts/fix-hang.sh
#
# Queued tasks stay in Redis. Tasks that are running when the worker restarts are lost.
# This only supports tools whose worker and Redis were created by scripts/deploy.js.

set -uo pipefail

fail() {
	echo "$*" >&2
	exit 1
}

account=$(id -un)
tool=${account#tools.}
[ "$account" != "$tool" ] || fail "Run this as a tool account, for example after: become novem-test"

kube() {
	kubectl --namespace="tool-$tool" "$@"
}

for job in refill-worker redis; do
	owned=$(kube get deployments -l "app.kubernetes.io/created-by=$tool,app.kubernetes.io/managed-by=toolforge-jobs-framework,app.kubernetes.io/name=$job" -o name) || fail "Could not look up the $job job."
	[ -n "$owned" ] || fail "Toolforge job $job not found for $tool; nothing was restarted."
done

umask 077
report="$HOME/fix-hang-$(date -u +%Y%m%dT%H%M%SZ).log"
worker_log="$HOME/refill-worker.err"

celery_ping() {
	kube exec deployment/refill-worker -- "/data/project/$tool/www/python/venv/bin/python" -m celery --workdir "/data/project/$tool/www/python/src" --config celeryconfig_toolforge -A refill.tasks inspect --timeout=5 ping
}

# Each step may fail without stopping the script, because a broken service is what it is meant to diagnose.
section() {
	echo
	echo "=== $1"
	shift
	"$@" 2>&1 || echo "(command failed)"
}

echo "Saving diagnostics to $report ..."
{
	section "Jobs" toolforge jobs list
	section "Pods" kube get pods -o wide
	section "Worker pod" kube describe pods -l app.kubernetes.io/name=refill-worker
	section "Redis pod" kube describe pods -l app.kubernetes.io/name=redis
	# shellcheck disable=SC2016
	section "Queued tasks" kube exec deployment/redis --request-timeout=15s -- /cnb/lifecycle/launcher -- sh -c 'REDISCLI_AUTH="$REDIS_PASSWORD" redis-cli -h redis --raw llen "$1"' _ "refill-$tool"
	section "Celery ping before the restart" celery_ping
	section "Last 300 lines of $worker_log" tail -n 300 "$worker_log"
} > "$report"

echo "Restarting the worker..."
kube rollout restart deployment/refill-worker || fail "Could not restart the worker. See $report"
kube rollout status deployment/refill-worker --timeout=120s || fail "The worker did not start. See $report and $worker_log"

echo "Waiting for the worker to respond..."
for _ in 1 2 3 4 5 6; do
	if celery_ping > /dev/null 2>&1; then
		echo "The worker is responding again. Diagnostics: $report"
		exit 0
	fi
	sleep 5
done

tail -n 40 "$worker_log" >&2
fail "The worker still does not respond. Check Redis and the log lines above. Diagnostics: $report"
