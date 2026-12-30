import os
from urllib.parse import quote

# Celery reads these shared settings from this module.
from celeryconfig import (  # noqa: F401
    broker_connection_timeout,
    broker_transport_options,
    imports,
    max_concurrency,
    min_concurrency,
    redis_retry_on_timeout,
    redis_socket_connect_timeout,
    redis_socket_timeout,
    result_backend_always_retry,
    result_backend_transport_options,
    task_annotations,
    task_publish_retry_policy,
    task_time_limit,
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
