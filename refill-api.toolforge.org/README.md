## Back end (https://refill-api.toolforge.org/)

The "scheduler": The ReFill API is a REST API running in Flask, a Python framework. It creates workers (see below).

The "worker": Python code that uses [Celery](https://github.com/celery/celery) and Redis to store and execute asynchronous jobs. The jobs get information about how to parse each URL from Wikimedia's Citoid API (https://en.wikipedia.org/api/rest_v1/data/citation), which uses Zotero.

Kubernetes is used in production to spawn multiple processes: one for the scheduler and one for the worker. See worker-deployment.yml.

### Architecture

See [ARCHITECTURE.md](ARCHITECTURE.md)

### Build Python dependencies for deployment

The local Docker image uses the selected Toolforge Python webservice image. The
repository is mounted at the same path as the selected Toolforge tool's home,
so Python writes the virtual environment directly to `www/python/venv` and its
libraries to `www/python/venv/lib/python3.13/site-packages`. The deployment
script passes `TOOLFORGE_TOOL_NAME` from its credentials into Docker Compose.
This matters because venv activation and executable scripts contain absolute
paths: a `novem-test` deployment must be built under
`/data/project/novem-test`, not `/data/project/refill-api`.

To manually build the current Python 3.13 environment for the production tool
from the repository root, run:

```powershell
cd refill-api.toolforge.org
docker compose build refill-api
docker compose run --rm refill-api bash -c 'set -eu; venv=/data/project/refill-api/www/python/venv; if [ -e "$venv" ]; then echo "Remove or move the existing www/python/venv before rebuilding." >&2; exit 1; fi; python3.13 -m venv --copies "$venv"; rm "$venv/lib64"; "$venv/bin/python" -m pip install -r /data/project/refill-api/www/python/src/requirements.txt; "$venv/bin/python" -m pip check; "$venv/bin/celery" --version'
```

The requirements file is exported from `Pipfile.lock` with
`pipenv requirements`, and both the `Pipfile` and the requirements target
Python 3.13. To update dependencies, regenerate them in a Python 3.13
environment (for example, in the Docker image) with `pipenv lock` followed by
`pipenv requirements > requirements.txt`.

The environment uses copied interpreters and omits the redundant `lib64`
symlink so it can be archived on Windows. The deploy script restores executable
permissions on its commands after upload. The environment is ignored by Git
but included in deployment. When running the Docker commands manually, move or
remove an existing `www/python/venv` before rebuilding; the deploy script does
this automatically.

### Testing locally

With Docker and Docker Compose installed, run the same Python 3.13 unit tests
and linters as CI from the repository root. These commands create temporary
environments inside containers and do not modify the deployment venv.

```powershell
cd refill-api.toolforge.org
docker compose build refill-api
docker compose run --rm -T refill-api bash -c 'set -eu; python3.13 -m venv /tmp/refill-test-env; /tmp/refill-test-env/bin/python -m pip install -r www/python/src/requirements.txt; export PYWIKIBOT_NO_USER_CONFIG=2 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD/www/python/src"; status=0; /tmp/refill-test-env/bin/python -m unittest discover -s www/python/src -t www/python/src || status=1; /tmp/refill-test-env/bin/python -m unittest discover -s tests/python -t tests || status=1; exit "$status"'
docker compose run --rm -T refill-api bash -c 'set -eu; python3.13 -m venv /tmp/refill-lint-env; /tmp/refill-lint-env/bin/python -m pip install tox==3.28.0; export PATH="/tmp/refill-lint-env/bin:$PATH"; tox --workdir /tmp/refill-tox -v'
```

The unit tests do not require a running local API or Redis. Existing test or
lint failures cause the corresponding command and CI job to fail.

Linting, import sorting and formatting use the version of Ruff pinned in `tox.ini`. From this directory, run `tox` to check both trees or `tox -e fix` to apply safe fixes and format them. Use `tox -e lint -- --statistics` for a summary. The rule groups are documented in `ruff.toml`. Run `ruff rule F401` with Ruff installed to explain an individual diagnostic.

Python tests under `tests/python/` mirror the source package directories; both they
and the existing tests under `www/python/src/` run in CI.
Keep the empty `__init__.py` files in the test directories: Python 3.13's
unittest discovery requires them to find the nested tests.

Failed tasks report `info.error.code` and `info.error.type` on both status endpoints when an exception is available. The codes `redirect`, `missing-page`, and `unexpected` distinguish common page errors from other failures. Exception messages and tracebacks remain in worker logs rather than being returned by the API; use the task ID to locate them.

### How to deploy

Copy `refill-api.toolforge.org/scripts/credentials.example.txt` to
`refill-api.toolforge.org/scripts/credentials.txt` and fill in the SSH
settings, the desired `TOOLFORGE_TOOL_NAME` (for example `novem-test`),
`TOOLFORGE_WEBSERVICE_TYPE=python3.13` and a strong `REDIS_PASSWORD`. Keep the
credentials file private; it is excluded from the upload. Then run:

```
cd refill-api.toolforge.org
node scripts/deploy.js
```

The script prompts for the SSH key passphrase before building or archiving, so no further input is needed during deployment. By default, it skips Docker and leaves the remote `www/python/venv` untouched; the remote environment must already contain Python and Celery. Use `--reupload-venv` to delete the remote environment and upload the local one. The local environment must be built for the selected tool name and Python version; the script checks for Python and Celery and rejects an environment older than `requirements.txt`, but does not otherwise verify its dependencies. Use `--pip-install --reupload-venv` to rebuild and upload it after changing the tool name, Python version or dependencies. `--pip-install` alone rebuilds the local environment but does not upload it.

The deployment script verifies the tool account, its home directory, the Kubernetes namespace, and the managed webservice and worker before uploading. On the default restart path it also checks the managed Redis deployment and authenticates a ping using the running Redis pod's credentials. By default it overlays the uploaded files without purging the tool home, then performs Kubernetes rollout restarts of `refill-worker` and the webservice so they load the changes. Redis, job definitions, and environment settings are left unchanged; files removed locally remain on Toolforge. Services continue running during the upload and may see a mixture of old and new files; restarting can interrupt active jobs and cause brief downtime. The script checks the worker rollout and Celery response, then the webservice rollout and public API readiness. If a step fails, deployment stops; inspect its error and the Toolforge logs before retrying.

Python processes do not automatically reload already imported code, so a default deployment restarts both the webservice (Flask) and the worker Celery). For `novem-test`, the restart commands are:

```bash
# worker
kubectl --namespace=tool-novem-test rollout restart deployment/refill-worker
# webservice
kubectl --namespace=tool-novem-test rollout restart deployment/novem-test
```

The script waits for the worker rollout and a Celery response before restarting the webservice, then waits for the webservice rollout. For other tools, the namespace and webservice deployment use the configured tool name.

Use `node scripts/deploy.js --rebuild-redis-and-workers` to explicitly rebuild the managed infrastructure. For a first deployment without a remote environment, also specify `--reupload-venv` (and `--pip-install` if the local environment needs building). This stops the webservice, deletes and recreates only the `refill-worker` and `redis` jobs, and recreates `REDIS_PASSWORD`, `CELERY_CONFIG_MODULE`, and `REFILL_TOOL_NAME`. It also removes unprotected home-directory files before extracting the upload, but preserves the remote venv unless `--reupload-venv` is set. This causes downtime, interrupts active jobs, and discards Redis's queued tasks and stored results. Other jobs and environment variables are not reset. The Celery queue is `refill-<tool name>`.

The script does not delete legacy deployments it did not create. In particular,
the existing `refill-api-worker` and `refill-api-scheduler` deployments use
shared Redis and need a separate migration before deploying to `refill-api`;
the script refuses to proceed while those legacy deployments exist. Switching
to the private Redis setup also changes where task results are stored, so old
results will not be available through the new backend.

The upload includes tracked files and non-ignored untracked files, which may be publicly readable. Untracked Git-ignored files and `scripts/credentials.txt` are excluded; `--reupload-venv` explicitly includes the normally ignored local venv. The default overlay does not remove previously uploaded files or caches. With `--pip-install`, the script builds the Python environment with Docker before creating the upload archive or connecting to Toolforge. An existing local `www/python/venv` is temporarily moved aside during the rebuild, restored if the Docker step fails, and replaced by the newly built environment on success. With `--reupload-venv`, the remote environment is deleted before upload; without an infrastructure rebuild, services remain running during this replacement and may fail until restarted. A failed upload can leave the remote environment incomplete. Docker with Compose is required for `--pip-install`. The tool name determines the Docker mount and venv paths. The selected webservice type selects the Docker image and Python executable; it changes the running webservice and worker images only when rebuilding infrastructure. The dependencies in `requirements.txt` are pinned for Python 3.13, so use a `python3.13` webservice type.

### Isolated novem-test worker (manual setup)

The test tool uses its own password-protected Redis service and the
`refill-novem-test` queue. These commands are only for `novem-test`; do not
run them as `refill-api`. As `tools.novem-test`, create Redis once:

```bash
toolforge envvars create REDIS_PASSWORD
toolforge jobs run --image tool-containers/redis:latest --command server --continuous --emails none --port 6379 redis
```

Choose a strong password when prompted and do not share it. After deploying the application, select the Toolforge Celery configuration for the test tool and start its worker:

```bash
toolforge envvars create CELERY_CONFIG_MODULE celeryconfig_toolforge
toolforge envvars create REFILL_TOOL_NAME novem-test
webservice python3.13 restart
toolforge jobs run --image python3.13 --command '/data/project/novem-test/www/python/venv/bin/python -m celery --workdir /data/project/novem-test/www/python/src --config celeryconfig_toolforge -A refill.tasks worker -Q refill-novem-test --concurrency=4 --loglevel=INFO' --mem 2Gi --health-check-script 'find /tmp/refill-worker-heartbeat -mmin -2 | grep -q .' --continuous --emails none refill-worker
```

The worker gets 2 GiB of memory and four processes. Without these options, Toolforge gives a job 512 MiB, and Celery starts one process for each CPU it detects, which can run the worker out of memory.

The worker updates `/tmp/refill-worker-heartbeat` every two seconds while its main loop is running. Toolforge restarts the worker if the health check finds that the file is missing or about two minutes old, for example because the worker hung after Redis was replaced. The check does not detect tasks that are stuck while the main loop keeps running. A restart loses running tasks, but queued tasks stay in Redis.

A normal deployment only restarts the existing worker job. To change any of these options, delete `refill-worker` and run the command above again. Before adding the health check to a worker created without it, deploy the code that updates the heartbeat file.

For a manual file deployment without the automated rebuild, restart the
webservice and worker:

```bash
webservice python3.13 restart
toolforge jobs restart refill-worker
```

Do not run `restart.sh` on the test tool: its Kubernetes configuration targets
production.

### How to set up ToolForge from scratch again

- Copy over the folder structure and settings files located in this repo's /refill-api.toolforge.org/ directory.
- The deploy script above does not migrate production's legacy worker and
  scheduler; production still requires a separate migration.
- SSH into ToolForge and run the following commands to start the webserver:

```
ssh login.toolforge.org
become refill-api
webservice python3.13 start
./restart.sh
```

### How to restart if it gets stuck

If tasks stay pending on a tool that was set up by the deployment script, such as `novem-test`, run:

```
ssh login.toolforge.org
become novem-test
bash scripts/fix-hang.sh
```

The script saves diagnostics to a `fix-hang-<time>.log` file in the tool's home directory, restarts the worker, and checks that it responds. Queued tasks stay in Redis, but tasks that are running are lost.

For the legacy `refill-api` setup, run:

```
ssh login.toolforge.org
become refill-api
webservice restart
./restart.sh
```

### Troubleshooting

#### `webservice status` says stopped, but `webservice python3.13 start` says the job is already running

This has occurred on `novem-test` even though its webservice was running.
Check the status with the webservice type specified, and inspect the jobs and
Kubernetes resources as `tools.novem-test`:

```bash
webservice python3.13 status
toolforge jobs list
kubectl get all -o wide
```

In the observed case, the typed status reported the webservice running and
the `novem-test` deployment and pod were ready. `redis` and `refill-worker`
are separate jobs; do not delete them to resolve this status mismatch. Check
that `https://novem-test.toolforge.org/` responds as well. If a restart is
needed after deployment, use `webservice python3.13 restart`, then check the
typed status and API again.

`webservice restart` without a type requires a `service.template` specifying
the type; otherwise use `webservice python3.13 restart` for this legacy service.
The reason untyped status returned a
different result in this case has not been established.

### Dependencies

* TODO
