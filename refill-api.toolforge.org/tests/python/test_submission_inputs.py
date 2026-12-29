import unittest
from contextlib import redirect_stdout
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

import app as backend
from celery.app.trace import build_tracer
from celery.utils.saferepr import saferepr
from refill.models import Context
from refill.utils.workload import WorkloadLimitError


class TestSubmissionInputs(unittest.TestCase):
    def setUp(self):
        self.client = backend.app.test_client()

    @patch("app.fixWikipage.apply_async", return_value=SimpleNamespace(id="fixture"))
    def test_private_draft_is_not_logged_and_preferences_are_completed(self, submit):
        draft = "private fixture draft"
        output = StringIO()
        with redirect_stdout(output):
            response = self.client.post(
                "/fixWikipage",
                json={
                    "page": "Example",
                    "wikicode": draft,
                    "preferences": {
                        "addAccessDates": True,
                        "dateFormat": {"fr": "dmy"},
                    },
                },
            )
        self.assertEqual(response.status_code, 202)
        self.assertNotIn(draft, output.getvalue())
        task = backend.fixWikipage
        message = task.app.amqp.as_task_v2(
            "fixture", task.name, **submit.call_args.kwargs
        )
        args, kwargs, _ = message.body
        self.assertEqual(kwargs["wikicode"], draft)
        self.assertEqual(
            kwargs["preferences"],
            {"addAccessDates": True, "dateFormat": {"en": "mdy", "fr": "dmy"}},
        )
        self.assertNotIn(draft, message.headers["kwargsrepr"])
        self.assertNotIn(
            draft, saferepr({"origWikicode": draft}, task.resultrepr_maxsize)
        )
        with (
            patch.object(task, "run", side_effect=ValueError("fixture failure")),
            self.assertLogs("celery.app.trace", level="ERROR") as logs,
        ):
            trace = build_tracer(task.name, task, app=task.app, eager=True)
            trace("fixture", args, kwargs, request=message.headers)
        self.assertEqual(logs.records[0].data["kwargs"], message.headers["kwargsrepr"])
        self.assertNotIn(draft, str(logs.records[0].data))

    @patch("app.fixWikipage.apply_async")
    def test_invalid_payloads_do_not_queue_work(self, submit):
        for data in (
            [],
            {"page": 123},
            {"page": "P", "code": ""},
            {"page": "P", "preferences": {"addAccessDates": "yes"}},
        ):
            with self.subTest(data=data):
                self.assertEqual(
                    self.client.post("/fixWikipage", json=data).status_code, 400
                )
        submit.assert_not_called()

    @patch("app.fixWikipage.apply_async")
    def test_submission_rejects_excessive_wikitext(self, submit):
        with patch("refill.utils.workload.MAX_WIKITEXT_BYTES", 6):
            response = self.client.post(
                "/fixWikipage", json={"page": "P", "wikicode": "字字字"}
            )
        self.assertEqual(response.status_code, 413)
        submit.assert_not_called()

    @patch("app.fixWikipage.apply_async")
    def test_submission_rejects_excessive_work_items_before_queuing(self, submit):
        with patch("refill.utils.workload.MAX_WORK_ITEMS", 1):
            response = self.client.post(
                "/fixWikipage",
                json={"page": "P", "wikicode": "<ref>A</ref> https://example.org/"},
            )
        self.assertEqual(response.status_code, 413)
        submit.assert_not_called()

    def test_worker_checks_document_before_scheduling_transforms(self):
        with patch("refill.utils.workload.MAX_WORK_ITEMS", 1):
            with self.assertRaises(WorkloadLimitError):
                Context().applyTransforms("<ref>A</ref><ref>B</ref>")
