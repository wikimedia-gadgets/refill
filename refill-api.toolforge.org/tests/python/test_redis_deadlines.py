import unittest
from unittest.mock import patch

import app
import celeryconfig
from kombu.exceptions import OperationalError


class TestFreezeRegression(unittest.TestCase):
    def test_redis_timeouts(self):
        assert celeryconfig.redis_socket_timeout == 5
        assert (
            celeryconfig.result_backend_transport_options["retry_policy"]["max_retries"]
            == 2
        )
        assert celeryconfig.broker_transport_options["socket_timeout"] == 5
        assert celeryconfig.task_publish_retry_policy["max_retries"] == 2

    def test_broker_unavailable_is_503(self):
        with patch.object(
            app.fixWikipage, "apply_async", side_effect=OperationalError("offline")
        ):
            response = app.app.test_client().post(
                "/fixWikipage", json={"page": "Example"}
            )
        self.assertEqual(response.status_code, 503)
        self.assertIn("may already have been accepted", response.json["message"])

    def test_status_stream_closes_cleanly_after_backend_failure(self):
        with (
            patch(
                "app.taskstatus.task_snapshot",
                side_effect=[("PENDING", None), OperationalError("offline")],
            ),
            patch("app.time.sleep"),
        ):
            response = app.app.test_client().get("/statusStream/fixWikipage/id")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json, [{"state": "PENDING", "info": {}}, {"flag": "END"}]
        )
