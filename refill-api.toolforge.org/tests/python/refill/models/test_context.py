import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from refill.models import Context


class TestContext(unittest.TestCase):
    def setUp(self):
        self.context = Context()
        self.addCleanup(self.context.executor.shutdown, wait=True)

    def test_preferences_and_date_template_override(self):
        self.context.attachPage(SimpleNamespace(site=SimpleNamespace(lang="en")))
        self.context.setPreferences({"dateFormat": {"en": "mdy"}})
        self.context.applyTransforms("{{Use dmy dates |date=2024}} text")
        self.assertEqual(self.context.getDateFormat(), "dmy")
        self.context.applyTransforms("text")
        self.assertEqual(self.context.getDateFormat(), "mdy")

    def test_date_format_without_page_is_false(self):
        self.assertFalse(self.context.getDateFormat())

    def test_transform_reports_progress_and_preserves_existing_markers(self):
        context = self.context

        class AppendText:
            def apply(self, wikicode):
                wikicode.append("RFLc0LFR new")
                context.reportChange({"old": "old", "new": "new"})
                context.reportProgress("SUCCESS", 1, {})

        context.transforms = [AppendText()]
        context.applyTransforms("original RFLc7LFR ")
        result = context.getResult()
        self.assertEqual(result["wikicode"], "original RFLc7LFR  new")
        self.assertEqual(result["markedWikicode"], "original RFLc7LFR RFLc0LFR new")
        self.assertEqual(result["origWikicode"], "original RFLc7LFR ")
        self.assertEqual(result["overall"]["percentage"], 1)
        self.assertEqual(result["changes"][0]["transform"], "AppendText")

    def test_error_reporting_and_task_updates(self):
        context = self.context
        task = Mock()
        context.attachTask(task)

        class ReportError:
            def apply(self, wikicode):
                context.reportError({"type": "problem"})
                context.reportProgress("FAILED", 0.5, {"reason": "problem"})

        context.transforms = [ReportError()]
        context.applyTransforms("text")
        result = context.getResult()
        self.assertEqual(
            result["errors"], [{"type": "problem", "transform": "ReportError"}]
        )
        self.assertEqual(result["overall"]["percentage"], 1)
        self.assertEqual(task.update_state.call_args[1]["state"], "PROGRESS")

    def test_result_contains_page_and_site_metadata(self):
        context = self.context
        site = SimpleNamespace(
            family=SimpleNamespace(name="wikipedia"),
            code="en",
            lang="en",
            hostname=lambda: "en.wikipedia.org",
            path=lambda: "/w",
            protocol=lambda: "https",
            getcurrenttimestamp=lambda: "20200102030405",
        )
        page = SimpleNamespace(
            site=site,
            title=lambda underscore=False: "Example_Page"
            if underscore
            else "Example Page",
            latest_revision=SimpleNamespace(
                revid=123,
                timestamp=SimpleNamespace(totimestampformat=lambda: "20200101000000"),
            ),
        )
        context.attachPage(page, source_revision=page.latest_revision)
        # A newer revision must not replace the captured edit base.
        page.latest_revision = SimpleNamespace(
            revid=456,
            timestamp=SimpleNamespace(totimestampformat=lambda: "20200102000000"),
        )

        class Noop:
            def apply(self, wikicode):
                pass

        context.transforms = [Noop()]
        context.applyTransforms("text")
        self.assertEqual(
            context.getResult()["wikipage"],
            {
                "fam": "wikipedia",
                "code": "en",
                "lang": "en",
                "page": "Example Page",
                "upage": "Example_Page",
                "domain": "en.wikipedia.org",
                "path": "/w",
                "protocol": "https",
                "sourceRevision": 123,
                "editTime": "20200101000000",
                "startTime": "20200102030405",
            },
        )

    def test_page_start_time_is_fetched_once_per_attached_page(self):
        context = self.context
        site = Mock()
        site.getcurrenttimestamp.return_value = "20200102030405"
        page = Mock(site=site)
        context.attachPage(page, source_revision=page.latest_revision)

        class Noop:
            def apply(self, wikicode):
                context.reportProgress("RUNNING", 0.5, {})

        context.attachTask(Mock())
        context.transforms = [Noop()]
        context.applyTransforms("text")
        first_result = context.getResult()
        self.assertEqual(first_result["wikipage"]["startTime"], "20200102030405")
        self.assertEqual(site.getcurrenttimestamp.call_count, 1)

        site.getcurrenttimestamp.return_value = "20200203040506"
        context.attachPage(page, source_revision=page.latest_revision)
        second_result = context.getResult()
        self.assertEqual(second_result["wikipage"]["startTime"], "20200203040506")
        self.assertEqual(site.getcurrenttimestamp.call_count, 2)

    def test_custom_text_can_return_without_edit_metadata(self):
        from unittest.mock import PropertyMock

        from pywikibot.exceptions import NoPageError

        page = Mock()
        latest_revision = PropertyMock(side_effect=NoPageError(page))
        type(page).latest_revision = latest_revision
        self.context.attachPage(page)

        class Noop:
            def apply(self, wikicode):
                pass

        self.context.transforms = [Noop()]
        self.context.applyTransforms("custom")
        self.assertEqual(self.context.getResult()["wikicode"], "custom")
        self.assertEqual(self.context.getResult()["wikipage"], {})
        latest_revision.assert_not_called()

    def test_custom_text_with_existing_page_has_no_edit_metadata(self):
        page = Mock()
        self.context.attachPage(page)
        self.assertEqual(self.context._get_page_metadata(), {})
        page.site.getcurrenttimestamp.assert_not_called()
        self.assertEqual(page.mock_calls, [])
