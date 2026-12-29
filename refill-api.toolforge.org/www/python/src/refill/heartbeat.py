"""Touch a file on each Celery heartbeat so the Toolforge health check can detect a hung worker."""

from pathlib import Path

from celery.signals import heartbeat_sent

# The health check in scripts/deploy.js reads this path.
HEARTBEAT_FILE = Path("/tmp/refill-worker-heartbeat")


@heartbeat_sent.connect
def touch_heartbeat_file(**_kwargs):
    HEARTBEAT_FILE.touch()
