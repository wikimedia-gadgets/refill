import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import Mock, patch

from celery.exceptions import Ignore
from refill import tasks
from refill.utils.useragent import PYWIKIBOT_USER_AGENT_FORMAT


class TestTasks(unittest.TestCase):
    def test_pywikibot_is_configured_with_the_tool_user_agent(self):
        self.assertEqual(
            tasks.pywikibot.config.user_agent_format, PYWIKIBOT_USER_AGENT_FORMAT
        )

    @patch("refill.tasks.FillExternal")
    @patch("refill.tasks.FillRef")
    @patch("refill.tasks.MergeRef")
    @patch("refill.tasks.Context")
    @patch("refill.tasks.pywikibot.Page")
    @patch("refill.tasks.pywikibot.Site")
    def test_explicit_wikicode_runs_transforms_without_fetching_page(
        self, site, page, context, merge, fill_ref, fill_external
    ):
        context.return_value.getResult.return_value = {"wikicode": "result"}
        result = tasks.fixWikipage.run(
            "Example",
            fam="wikipedia",
            code="en",
            wikicode="source",
            preferences={"addAccessDates": True},
        )
        site.assert_called_once_with(fam="wikipedia", code="en")
        page.assert_called_once_with(site.return_value, "Example")
        page.return_value.get.assert_not_called()
        context.return_value.attachPage.assert_called_once_with(
            page.return_value, source_revision=None
        )
        context.return_value.setPreferences.assert_called_once_with(
            {"addAccessDates": True}
        )
        context.return_value.applyTransforms.assert_called_once_with("source")
        self.assertEqual(result, {"wikicode": "result"})
        self.assertEqual(
            context.return_value.transforms,
            [
                merge.return_value,
                fill_ref.return_value,
                merge.return_value,
                fill_external.return_value,
            ],
        )
        self.assertEqual(merge.call_count, 2)
        context.return_value.executor.shutdown.assert_called_once_with(
            wait=False, cancel_futures=True
        )

    def test_task_returns_with_stalled_citation_and_external_workers(self):
        blocked = {"reference": Event(), "external": Event()}
        release = Event()
        parser = Mock()

        def provide_title(citation):
            name = citation.url.rsplit("/", 1)[-1]
            if name in blocked:
                blocked[name].set()
                release.wait(5)
            citation.title = "Fetched title"

        parser.apply.side_effect = provide_title
        page = Mock(return_value="Example")
        page.site.lang = "en"
        inputWikitext = (
            "<ref>https://example.org/fast</ref>"
            "<ref>https://example.org/reference</ref> https://example.org/external"
        )
        expectedWikitext = (
            "<ref>{{Cite web|url=https://example.org/fast|title=Fetched title}}</ref>"
            "<ref>https://example.org/reference</ref> https://example.org/external"
        )
        with (
            patch("refill.tasks.pywikibot.Site"),
            patch("refill.tasks.pywikibot.Page", return_value=page),
            patch.object(tasks.fixWikipage, "update_state"),
            patch("refill.transforms.fillref.DefaultChain", [parser]),
            patch("refill.transforms.fillexternal.DefaultChain", [parser]),
            patch("refill.transforms.fillref.FILL_TIMEOUT_SECONDS", 0.5),
            patch("refill.transforms.fillexternal.FILL_TIMEOUT_SECONDS", 0.5),
            ThreadPoolExecutor(max_workers=1) as worker,
        ):
            job = worker.submit(
                tasks.fixWikipage.run, "Example", wikicode=inputWikitext
            )
            try:
                for started in blocked.values():
                    self.assertTrue(started.wait(2))
                result = job.result(timeout=2)
                self.assertEqual(result["overall"]["percentage"], 1)
                self.assertEqual(len(result["changes"]), 1)
                self.assertEqual(
                    [error["type"] for error in result["errors"]],
                    ["TimeoutError", "TimeoutError"],
                )
                self.assertIn(
                    "<ref>RFLe0LFRhttps://example.org/reference</ref>",
                    result["markedWikicode"],
                )
                self.assertEqual(result["wikicode"], expectedWikitext)
            finally:
                release.set()
        self.assertEqual(len(result["changes"]), 1)
        self.assertEqual(len(result["errors"]), 2)

    @patch("refill.tasks.FillExternal")
    @patch("refill.tasks.FillRef")
    @patch("refill.tasks.MergeRef")
    @patch("refill.tasks.Context")
    @patch("refill.tasks.pywikibot.Page")
    @patch("refill.tasks.pywikibot.Site")
    def test_missing_wikicode_fetches_page(
        self, site, page, context, merge, fill_ref, fill_external
    ):
        page.return_value.get.return_value = "different revision"
        revision = page.return_value.latest_revision
        revision.revid = 123
        revision.text = "fetched"
        tasks.fixWikipage.run("Example")
        page.return_value.get.assert_called_once_with()
        context.return_value.attachPage.assert_called_once_with(
            page.return_value, source_revision=revision
        )
        context.return_value.applyTransforms.assert_called_once_with("fetched")

    @patch("refill.tasks.pywikibot.Page")
    @patch("refill.tasks.pywikibot.Site")
    def test_unreadable_revision_fails(self, site, page):
        page.return_value.latest_revision.text = None
        with self.assertRaisesRegex(ValueError, "no readable wikitext"):
            tasks.fixWikipage.run("Example")

    @patch("refill.tasks.pywikibot.Page")
    @patch("refill.tasks.pywikibot.Site")
    def test_page_fetch_failure_propagates(self, site, page):
        page.return_value.get.side_effect = ValueError("page unavailable")
        with self.assertRaisesRegex(ValueError, "page unavailable"):
            tasks.fixWikipage.run("Example")

    def test_failure_and_revocation_update_state_and_stop(self):
        for task, state in ((tasks.fail, "FAILURE"), (tasks.revoke, "REVOKED")):
            with self.subTest(state=state), patch.object(
                task, "update_state"
            ) as update:
                with self.assertRaises(Ignore):
                    task.run()
                update.assert_called_once_with(state=state)
