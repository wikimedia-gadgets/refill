import json
import unittest

from ._celery_helpers import run_config


class TestToolforgeCeleryConfig(unittest.TestCase):
    def test_toolforge_config_uses_the_selected_tool_queue(self):
        for tool_name in ("novem-test", "refill-api"):
            with self.subTest(tool_name=tool_name):
                result = run_config(
                    "test:@/% password", "celeryconfig_toolforge", tool_name
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                url = "redis://:test%3A%40%2F%25%20password@redis:6379/0"
                self.assertEqual(
                    json.loads(result.stdout),
                    [url, url, "refill-" + tool_name, 900, True],
                )

    def test_toolforge_config_requires_the_tool_name(self):
        result = run_config("password", "celeryconfig_toolforge")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("REFILL_TOOL_NAME is required", result.stderr)
