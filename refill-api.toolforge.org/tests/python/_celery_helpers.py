import os
import subprocess
import sys
import tempfile
from pathlib import Path

SOURCE_DIR = Path(__file__).resolve().parents[2] / "www" / "python" / "src"


def run_config(password, module, tool_name=None):
    env = os.environ.copy()
    env.pop("REDIS_PASSWORD", None)
    env.pop("REFILL_TOOL_NAME", None)
    if password is not None:
        env["REDIS_PASSWORD"] = password
    if tool_name is not None:
        env["REFILL_TOOL_NAME"] = tool_name
    env["CELERY_CONFIG_MODULE"] = module
    env["PYTHONPATH"] = str(SOURCE_DIR)
    env["PYWIKIBOT_NO_USER_CONFIG"] = "2"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    with tempfile.TemporaryDirectory() as workdir:
        return subprocess.run(
            [
                sys.executable,
                "-c",
                "import json; from refill.tasks import app; "
                "print(json.dumps([app.conf.broker_url, "
                "app.conf.result_backend, app.conf.task_default_queue, "
                "app.conf.task_time_limit, app.conf.task_track_started]))",
            ],
            cwd=workdir,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
        )
