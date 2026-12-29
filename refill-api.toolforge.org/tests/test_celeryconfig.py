import unittest

import celeryconfig


class TestCeleryConfig(unittest.TestCase):
    def test_production_worker_broker_and_result_backend_match(self):
        self.assertEqual(celeryconfig.broker_url, "redis://tools-redis/11")
        self.assertEqual(celeryconfig.result_backend, celeryconfig.broker_url)
        self.assertEqual(celeryconfig.task_default_queue, "refill-api-r20210330")

    def test_stuck_tasks_are_killed_after_15_minutes(self):
        self.assertEqual(celeryconfig.task_time_limit, 900)

    def test_started_tasks_are_tracked(self):
        self.assertIs(celeryconfig.task_track_started, True)

    def test_production_worker_import_and_rate_limit(self):
        self.assertIn("refill.tasks", celeryconfig.imports)
        self.assertEqual(celeryconfig.task_annotations["*"]["rate_limit"], "5/s")
        self.assertLessEqual(celeryconfig.min_concurrency, celeryconfig.max_concurrency)
