"""Exercise the Flask routes with a real Celery worker and a disposable Redis."""

import os
import time
import unittest
from threading import Barrier, Event
from unittest.mock import patch
from uuid import uuid4

# Never use the application's default Toolforge broker for these tests.
redis_url = "redis://127.0.0.1:16380/0"
os.environ.update(CELERY_BROKER_URL=redis_url, CELERY_RESULT_BACKEND=redis_url)

import app as backend  # noqa: E402
from celery.contrib.testing.worker import start_worker  # noqa: E402
from refill import tasks  # noqa: E402
from refill.utils.workload import MAX_WIKITEXT_BYTES, MAX_WORK_ITEMS  # noqa: E402


class LocalMetadata:
    def apply(self, citation):
        citation.title = "Title " + citation.url.rsplit("/", 1)[1]


class WorkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tasks.app.conf.task_default_queue = "deep-" + uuid4().hex
        cls.enterClassContext(patch("refill.tasks.pywikibot.Site"))
        cls.enterClassContext(patch("refill.tasks.pywikibot.Page", return_value=None))
        for module in ("fillref", "fillexternal"):
            cls.enterClassContext(
                patch(f"refill.transforms.{module}.DefaultChain", [LocalMetadata()])
            )
        cls.enterClassContext(
            start_worker(
                tasks.app, pool="threads", concurrency=2, perform_ping_check=False
            )
        )

    def setUp(self):
        self.client = backend.app.test_client()

    def submit(self, text, expected=202):
        response = self.client.post(
            "/fixWikipage",
            json={
                "page": "Example",
                "wikicode": text,
                "preferences": {"addAccessDates": False},
            },
        )
        self.assertEqual(response.status_code, expected)
        return response.json

    def finish(self, task, state="SUCCESS"):
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            response = self.client.get(task["statusUrl"])
            self.assertEqual(response.status_code, 200)
            result = response.json
            if result["state"] in ("SUCCESS", "FAILURE", "REVOKED"):
                self.assertEqual(result["state"], state, task["taskId"])
                return result["info"]
            time.sleep(0.2)
        self.fail(f"Timed out waiting for {task['taskId']}")

    def test_workload_boundaries(self):
        count = MAX_WORK_ITEMS
        text = "".join(f"<ref>https://example.org/{i}</ref>" for i in range(count))
        expected = "".join(
            f"<ref>{{{{Cite web|url=https://example.org/{i}|title=Title {i}}}}}</ref>"
            for i in range(count)
        )
        info = self.finish(self.submit(text))
        self.assertEqual(info["errors"], [])
        self.assertEqual(len(info["changes"]), count)
        self.assertEqual(info["wikicode"], expected)
        self.submit("<ref>X</ref>" * (MAX_WORK_ITEMS + 1), expected=413)
        self.submit("x" * (MAX_WIKITEXT_BYTES + 1), expected=413)

    def test_two_jobs_overlap_without_mixing_results(self):
        concurrent = Barrier(2, timeout=15)

        def synchronize(citation):
            concurrent.wait()
            citation.title = "Test"

        with patch.object(LocalMetadata, "apply", side_effect=synchronize):
            jobs = [self.submit(f"<ref>https://example.org/{n}</ref>") for n in (1, 2)]
            self.assertNotEqual(jobs[0]["taskId"], jobs[1]["taskId"])
            for n, job in enumerate(jobs, 1):
                info = self.finish(job)
                self.assertEqual(info["errors"], [])
                self.assertEqual(
                    info["wikicode"],
                    f"<ref>{{{{Cite web|url=https://example.org/{n}|title=Test}}}}</ref>",
                )
                stream = self.client.get(job["statusStreamUrl"])
                self.assertEqual(stream.status_code, 200)
                self.assertEqual(stream.json[-1], {"flag": "END"})
                self.assertEqual(stream.json[-2]["info"]["wikicode"], info["wikicode"])

    def test_stalled_fetch_failure_and_recovery(self):
        release = Event()
        text = "<ref>https://example.org/stalled</ref>"
        with (
            patch("refill.transforms.fillref.FILL_TIMEOUT_SECONDS", 1),
            patch.object(
                LocalMetadata, "apply", side_effect=lambda _: release.wait(12)
            ),
        ):
            try:
                info = self.finish(self.submit(text))
                self.assertEqual(info["wikicode"], text)
                self.assertEqual([e["type"] for e in info["errors"]], ["TimeoutError"])
            finally:
                release.set()

        with patch(
            "refill.tasks.pywikibot.Site", side_effect=ValueError("test failure")
        ):
            failed = self.finish(self.submit("Failed job"), "FAILURE")
            self.assertEqual(failed["error"]["type"], "ValueError")
        self.assertEqual(self.finish(self.submit("Next job"))["wikicode"], "Next job")


if __name__ == "__main__":
    unittest.main(verbosity=2)
