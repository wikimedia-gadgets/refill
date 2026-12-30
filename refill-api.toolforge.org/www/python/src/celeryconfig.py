# Shared task settings imported by celeryconfig_toolforge.py

# List of modules to import when the Celery worker starts.
imports = ("refill.tasks",)

# Broker settings.
broker_url = "redis://tools-redis/11"

# Using the database to store task state and results.
result_backend = "redis://tools-redis/11"

broker_connection_timeout = 5
broker_transport_options = {
    "socket_connect_timeout": 5,
    "socket_timeout": 5,
    "retry_on_timeout": False,
}
redis_socket_connect_timeout = 5
redis_socket_timeout = 5
redis_retry_on_timeout = False
result_backend_always_retry = False
result_backend_transport_options = {
    "retry_policy": {
        "max_retries": 2,
        "interval_start": 0,
        "interval_step": 0.5,
        "interval_max": 1,
    }
}
task_publish_retry_policy = {
    "max_retries": 2,
    "interval_start": 0,
    "interval_step": 0.5,
    "interval_max": 1,
}

# Autoscaling
max_concurrency = 100
min_concurrency = 10

# Kill a task that runs longer than 15 minutes, so that a stuck task cannot occupy a worker process forever. The slowest of 32,320 successful tasks on novem-test took about 7.5 minutes.
task_time_limit = 15 * 60

task_annotations = {"*": {"rate_limit": "5/s"}}
task_default_queue = "refill-api-r20210330"
