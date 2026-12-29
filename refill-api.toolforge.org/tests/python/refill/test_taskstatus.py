import unittest
from unittest.mock import patch

from celery import Celery, Task
from kombu.exceptions import EncodeError, OperationalError
from refill.taskstatus import TrackedPageTask, task_snapshot


class TestTrackedPageTask(unittest.TestCase):
    def setUp(self):
        app = Celery(
            "test-page-task",
            broker="memory://",
            backend="cache+memory://",
            set_as_current=False,
        )
        self.addCleanup(app.close)

        @app.task(base=TrackedPageTask, shared=False)
        def page_job(page):
            return page

        self.task = page_job

    def test_invalid_arguments_never_register_pending(self):
        with patch.object(self.task.backend, "store_result") as store_result:
            with self.assertRaises(TypeError):
                self.task.delay()
        store_result.assert_not_called()

    def test_message_encoding_failure_clears_pending(self):
        task_id = "page-job-encode-error"
        with patch("refill.taskstatus.uuid", return_value=task_id):
            with self.assertRaises(EncodeError):
                self.task.delay(object())
        self.assertIsNone(task_snapshot(self.task.AsyncResult(task_id)))

    def test_unknown_broker_outcome_preserves_pending(self):
        task_id = "page-job-broker-error"
        with (
            patch("refill.taskstatus.uuid", return_value=task_id),
            patch.object(Task, "apply_async", side_effect=OperationalError),
        ):
            with self.assertRaises(OperationalError):
                self.task.delay("Example")
        self.assertEqual(
            task_snapshot(self.task.AsyncResult(task_id)), ("PENDING", None)
        )
        self.task.backend.forget(task_id)

    def test_encoding_failure_preserves_existing_pending_id(self):
        task_id = "page-job-existing-id"
        self.task.backend.store_result(task_id, None, "PENDING")
        self.addCleanup(self.task.backend.forget, task_id)
        with self.assertRaises(EncodeError):
            self.task.apply_async(args=(object(),), task_id=task_id)
        self.assertEqual(
            task_snapshot(self.task.AsyncResult(task_id)), ("PENDING", None)
        )

    def test_error_after_worker_progress_preserves_progress(self):
        task_id = "page-job-running"
        self.addCleanup(self.task.backend.forget, task_id)

        def publish(*args, **kwargs):
            self.task.backend.store_result(task_id, {"count": 1}, "PROGRESS")
            raise EncodeError("error after dispatch")

        with (
            patch("refill.taskstatus.uuid", return_value=task_id),
            patch.object(Task, "apply_async", side_effect=publish),
        ):
            with self.assertRaises(EncodeError):
                self.task.delay("Example")
        self.assertEqual(
            task_snapshot(self.task.AsyncResult(task_id)), ("PROGRESS", {"count": 1})
        )
