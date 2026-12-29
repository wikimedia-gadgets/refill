import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import app as backend
from celery import Celery
from pywikibot.exceptions import IsRedirectPageError, NoPageError


def result_with(state, info):
    result = SimpleNamespace(state=state, info=info, id="id", backend=Mock())
    result.backend.get_task_meta.side_effect = lambda _: {
        "status": result.state,
        "result": result.info,
        "task_id": result.id,
    }
    return result


class TestAPI(unittest.TestCase):
    def setUp(self):
        self.client = backend.app.test_client()

    @patch("app.fixWikipage.apply_async")
    def test_submitting_page_queues_task_with_defaults(self, submit):
        submit.return_value = SimpleNamespace(id="task-123")
        response = self.client.post("/fixWikipage", json={"page": "Example"})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json["taskId"], "task-123")
        self.assertEqual(response.json["taskName"], "fixWikipage")
        self.assertEqual(response.json["statusUrl"], "/status/fixWikipage/task-123")
        self.assertEqual(
            response.json["statusStreamUrl"], "/statusStream/fixWikipage/task-123"
        )
        task = Mock()
        task.AsyncResult.return_value = result_with("SUCCESS", {"result": "done"})
        with patch.dict(backend.TASK_MAPPING, {"fixWikipage": task}):
            status = self.client.get(response.json["statusUrl"])
            stream = self.client.get(response.json["statusStreamUrl"])
            self.assertEqual(status.status_code, 200)
            self.assertEqual(
                status.json, {"state": "SUCCESS", "info": {"result": "done"}}
            )
            self.assertEqual(stream.status_code, 200)
            self.assertEqual(
                stream.json,
                [{"state": "SUCCESS", "info": {"result": "done"}}, {"flag": "END"}],
            )
        self.assertEqual(task.AsyncResult.call_count, 2)
        task.AsyncResult.assert_called_with("task-123")
        submit.assert_called_once_with(
            kwargs={
                "page": "Example",
                "fam": "wikipedia",
                "code": "en",
                "wikicode": "",
                "preferences": {"dateFormat": {"en": "mdy"}, "addAccessDates": False},
            },
            kwargsrepr="{<submission redacted>}",
            expires=3600,
        )

    @patch("app.fixWikipage.apply_async")
    def test_missing_page_is_rejected_without_submitting_task(self, submit):
        response = self.client.post("/fixWikipage", json={"page": ""})
        self.assertEqual(response.status_code, 400)
        submit.assert_not_called()

    @patch("app.fixWikipage.apply_async")
    def test_explicit_preferences_and_wikicode_are_passed_through(self, submit):
        submit.return_value = SimpleNamespace(id="task-123")
        response = self.client.post(
            "/fixWikipage",
            json={
                "page": "Example",
                "fam": "wiktionary",
                "code": "fr",
                "wikicode": "text",
                "preferences": {"addAccessDates": True},
            },
        )
        self.assertEqual(response.status_code, 202)
        payload = submit.call_args.kwargs["kwargs"]
        self.assertEqual(payload["fam"], "wiktionary")
        self.assertEqual(payload["code"], "fr")
        self.assertEqual(payload["wikicode"], "text")
        self.assertTrue(payload["preferences"]["addAccessDates"])

    def test_unknown_task_name_is_rejected(self):
        self.assertEqual(self.client.get("/status/not-a-task/id").status_code, 400)
        self.assertEqual(
            self.client.get("/statusStream/not-a-task/id").status_code, 400
        )

    def test_status_returns_state_and_metadata(self):
        task = Mock()
        task.AsyncResult.return_value = result_with("SUCCESS", {"result": "done"})
        with patch.dict(backend.TASK_MAPPING, {"test": task}):
            response = self.client.get("/status/test/id")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json, {"state": "SUCCESS", "info": {"result": "done"}}
        )
        task.AsyncResult.assert_called_once_with("id")

    def test_status_stream_terminates_after_success(self):
        task = Mock()
        task.AsyncResult.return_value = result_with("SUCCESS", {"result": "done"})
        with patch.dict(backend.TASK_MAPPING, {"test": task}):
            response = self.client.get("/statusStream/test/id")
            self.assertEqual(
                response.json,
                [
                    {"state": "SUCCESS", "info": {"result": "done"}},
                    {"flag": "END"},
                ],
            )

    def test_failure_details_are_serialized_by_both_status_endpoints(self):
        cases = [
            (IsRedirectPageError(123), "redirect", "IsRedirectPageError"),
            (NoPageError(123), "missing-page", "NoPageError"),
            (ValueError("private diagnostic"), "unexpected", "ValueError"),
        ]
        for error, code, error_type in cases:
            with self.subTest(code=code):
                task = Mock()
                task.AsyncResult.return_value = result_with("FAILURE", error)
                expected = {
                    "state": "FAILURE",
                    "info": {"error": {"code": code, "type": error_type}},
                }
                with patch.dict(backend.TASK_MAPPING, {"test": task}):
                    status = self.client.get("/status/test/id")
                    stream = self.client.get("/statusStream/test/id")
                    self.assertEqual(status.status_code, 200)
                    self.assertEqual(status.json, expected)
                    self.assertEqual(stream.json, [expected, {"flag": "END"}])
                    self.assertNotIn(
                        "private diagnostic", status.get_data(as_text=True)
                    )
                    self.assertNotIn(
                        "private diagnostic", stream.get_data(as_text=True)
                    )

    def test_started_task_does_not_expose_worker_details(self):
        task = Mock()
        result = result_with("STARTED", {"pid": 14, "hostname": "celery@worker"})
        task.AsyncResult.return_value = result

        def finish(_seconds):
            result.state, result.info = "SUCCESS", {"result": "done"}

        with patch.dict(backend.TASK_MAPPING, {"test": task}), patch(
            "app.time.sleep", side_effect=finish
        ):
            self.assertEqual(
                self.client.get("/status/test/id").json,
                {"state": "STARTED", "info": None},
            )
            self.assertEqual(
                self.client.get("/statusStream/test/id").json,
                [
                    {"state": "STARTED", "info": {}},
                    {"state": "SUCCESS", "info": {"result": "done"}},
                    {"flag": "END"},
                ],
            )

    def test_failure_without_exception_details_remains_serializable(self):
        task = Mock()
        task.AsyncResult.return_value = result_with("FAILURE", None)
        with patch.dict(backend.TASK_MAPPING, {"test": task}):
            self.assertEqual(
                self.client.get("/status/test/id").json,
                {"state": "FAILURE", "info": None},
            )
            self.assertEqual(
                self.client.get("/statusStream/test/id").json,
                [{"state": "FAILURE", "info": {}}, {"flag": "END"}],
            )

    def test_expired_task_is_reported_as_revoked_by_both_status_endpoints(self):
        celery_app = Celery("test", backend="cache+memory://", set_as_current=False)
        celery_app.backend.mark_as_revoked("expired-task", "expired")
        task = Mock()
        task.AsyncResult.side_effect = celery_app.AsyncResult
        with patch.dict(backend.TASK_MAPPING, {"test": task}):
            self.assertEqual(
                self.client.get("/status/test/expired-task").json,
                {"state": "REVOKED", "info": None},
            )
            self.assertEqual(
                self.client.get("/statusStream/test/expired-task").json,
                [{"state": "REVOKED", "info": {}}, {"flag": "END"}],
            )

    def test_serialized_celery_exception_retains_redirect_classification(self):
        celery_app = Celery("test", backend="cache+memory://")
        celery_app.backend.store_result(
            "redirect-task", IsRedirectPageError(123), "FAILURE"
        )
        task = Mock()
        task.AsyncResult.side_effect = celery_app.AsyncResult
        with patch.dict(backend.TASK_MAPPING, {"test": task}):
            response = self.client.get("/statusStream/test/redirect-task")
            self.assertEqual(
                response.json[0]["info"]["error"],
                {"code": "redirect", "type": "IsRedirectPageError"},
            )

    def test_status_stream_sends_original_page_only_once(self):
        task = Mock()
        result = result_with(
            "PROGRESS", {"origWikicode": "original", "wikipage": {"page": "Example"}}
        )
        task.AsyncResult.return_value = result

        def finish(_seconds):
            result.state = "SUCCESS"

        with patch.dict(backend.TASK_MAPPING, {"test": task}), patch(
            "app.time.sleep", side_effect=finish
        ):
            response = self.client.get("/statusStream/test/id")
            self.assertEqual(
                response.json,
                [
                    {
                        "state": "PROGRESS",
                        "info": {
                            "origWikicode": "original",
                            "wikipage": {"page": "Example"},
                        },
                    },
                    {"state": "SUCCESS", "info": {}},
                    {"flag": "END"},
                ],
            )

    def test_missing_task_result_is_404(self):
        task = Mock()
        memory = Celery("test", backend="cache+memory://")
        task.AsyncResult.side_effect = memory.AsyncResult
        with patch.dict(backend.TASK_MAPPING, {"test": task}):
            self.assertEqual(self.client.get("/status/test/id").status_code, 404)
            self.assertEqual(self.client.get("/statusStream/test/id").status_code, 404)

    def test_task_removed_during_stream_has_a_distinct_terminal_error(self):
        memory = Celery("test", backend="cache+memory://", set_as_current=False)
        task = Mock()
        task.AsyncResult.side_effect = memory.AsyncResult
        task_id = "removed-during-stream"
        memory.backend.store_result(task_id, None, "PENDING")

        with (
            patch.dict(backend.TASK_MAPPING, {"test": task}),
            patch(
                "app.time.sleep", side_effect=lambda _: memory.backend.forget(task_id)
            ),
        ):
            status_url = "/status/test/" + task_id
            stream_url = "/statusStream/test/" + task_id
            response = self.client.get(stream_url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                response.json,
                [
                    {"state": "PENDING", "info": {}},
                    {
                        "state": "FAILURE",
                        "info": {"error": {"code": "task-unavailable"}},
                    },
                    {"flag": "END"},
                ],
            )
            self.assertEqual(self.client.get(status_url).status_code, 404)
            self.assertEqual(self.client.get(stream_url).status_code, 404)

    def test_registered_pending_job_is_distinct_from_unknown_id(self):
        memory = Celery("test", backend="cache+memory://")
        memory.backend.store_result("registered", None, "PENDING")
        task = Mock()
        task.AsyncResult.side_effect = memory.AsyncResult
        with patch.dict(backend.TASK_MAPPING, {"test": task}), patch("app.time.sleep"):
            self.assertEqual(
                self.client.get("/status/test/registered").json["state"], "PENDING"
            )
            stream = self.client.get("/statusStream/test/registered")
            self.assertEqual(stream.json[0]["state"], "PENDING")
            self.assertEqual(
                self.client.get("/status/test/unregistered").status_code, 404
            )
