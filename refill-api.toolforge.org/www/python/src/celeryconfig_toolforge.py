import os
from urllib.parse import quote

# Celery reads these shared settings from this module.
from celeryconfig import (  # noqa: F401
    imports,
    max_concurrency,
    min_concurrency,
    task_annotations,
    task_soft_time_limit,
    task_time_limit,
    task_track_started,
)

_password = os.environ.get("REDIS_PASSWORD")
if not _password:
    raise RuntimeError("REDIS_PASSWORD is required for the Toolforge Redis service")

_tool_name = os.environ.get("REFILL_TOOL_NAME")
if not _tool_name:
    raise RuntimeError("REFILL_TOOL_NAME is required for the Toolforge Celery queue")

broker_url = "redis://:{}@redis:6379/0".format(quote(_password, safe=""))
result_backend = broker_url
task_default_queue = "refill-" + _tool_name
