# Shared task settings imported by celeryconfig_toolforge.py

# List of modules to import when the Celery worker starts.
imports = ("refill.tasks",)

# Broker settings.
broker_url = "redis://tools-redis/11"

# Using the database to store task state and results.
result_backend = "redis://tools-redis/11"

# Autoscaling
max_concurrency = 100
min_concurrency = 10

# Kill a task that runs longer than 15 minutes, so that a stuck task cannot occupy a worker process forever. The slowest of 32,320 successful tasks on novem-test took about 7.5 minutes.
task_time_limit = 15 * 60

# Report STARTED once a worker picks up a task, so that PENDING only means waiting.
task_track_started = True

task_annotations = {"*": {"rate_limit": "5/s"}}
task_default_queue = "refill-api-r20210330"
