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

# Bound execution, not queue wait. Prefork enforces the hard limit.
task_soft_time_limit = 450
task_time_limit = 480
task_track_started = True

task_annotations = {"*": {"rate_limit": "5/s"}}
task_default_queue = "refill-api-r20210330"
