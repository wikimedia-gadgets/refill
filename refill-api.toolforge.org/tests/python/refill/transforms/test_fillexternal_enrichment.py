from unittest.mock import Mock, patch

from refill.dataparsers import Citoid, Download, ParseURL, Title
from refill.transforms import FillExternal
from requests import RequestException

from ._helpers import ContextTestCase

URL = "https://example.org/report"
TITLE = "Publisher report"


def document(url, title):
    body = f"<title>{title}</title>".encode("utf-8") if title else b"<html></html>"
    response = Mock(
        status_code=200, url=url, headers={"Content-Type": "text/html"}, content=body
    )
    response.raw.read.return_value = body
    return response


class TestFillExternalEnrichment(ContextTestCase):
    def test_keeps_html_title_when_optional_provider_request_fails(self):
        upstream = [document(URL, TITLE), RequestException("provider unavailable")]
        with patch("refill.utils.session.get", side_effect=upstream):
            result = self.apply(FillExternal(self.context), URL)
        self.assertEqual(result, f"[{URL} {TITLE}]")
        self.assertEqual(self.context.errors, [])

    def test_keeps_html_title_when_optional_provider_raises_value_error(self):
        upstream = [document(URL, TITLE), ValueError("invalid metadata")]
        with patch("refill.utils.session.get", side_effect=upstream):
            result = self.apply(FillExternal(self.context), URL)
        self.assertEqual(result, f"[{URL} {TITLE}]")
        self.assertEqual(self.context.errors, [])

    def test_rolls_back_failed_optional_parser_mutations_and_continues(self):
        initial = Title()
        failing = Citoid()
        later = Title()

        def supply_title(citation):
            citation.title = TITLE
            citation.authors = ["Earlier author"]
            citation.raw["extra"] = {"labels": ["Earlier value"]}

        def fail(citation):
            citation.title = "Incorrect title"
            citation.authors.append("Incorrect author")
            citation.raw["extra"]["labels"].append("Incorrect value")
            citation.raw["extra"]["new"] = True
            raise ValueError("invalid metadata")

        def verify_and_enrich(citation):
            self.assertEqual(citation.title, TITLE)
            self.assertEqual(citation.authors, ["Earlier author"])
            self.assertEqual(citation.raw["extra"], {"labels": ["Earlier value"]})
            self.assertTrue(citation.isOriginal("url"))
            self.assertTrue(citation.isDerived("title"))
            citation.title += " updated"

        with (
            patch.object(initial, "apply", side_effect=supply_title),
            patch.object(failing, "apply", side_effect=fail),
            patch.object(later, "apply", side_effect=verify_and_enrich) as later_apply,
            patch(
                "refill.transforms.fillexternal.DefaultChain", [initial, failing, later]
            ),
        ):
            result = self.apply(FillExternal(self.context), URL)
        self.assertEqual(result, f"[{URL} {TITLE} updated]")
        later_apply.assert_called_once()
        self.assertEqual(self.context.errors, [])

    def test_later_optional_stage_can_supply_a_title(self):
        chain = [ParseURL(), Download(), Citoid(), Title()]
        upstream = [document(URL, TITLE), RequestException("provider unavailable")]
        with (
            patch("refill.transforms.fillexternal.DefaultChain", chain),
            patch("refill.utils.session.get", side_effect=upstream),
        ):
            result = self.apply(FillExternal(self.context), URL)
        self.assertEqual(result, f"[{URL} {TITLE}]")
        self.assertEqual(self.context.errors, [])

    def test_successful_optional_provider_title_is_retained(self):
        provider = Mock(status_code=200)
        provider.json.return_value = [
            {"itemType": "webpage", "title": "Provider title"}
        ]
        upstream = [document(URL, ""), provider]
        with patch("refill.utils.session.get", side_effect=upstream):
            result = self.apply(FillExternal(self.context), URL)
        self.assertEqual(result, f"[{URL} Provider title]")
        self.assertEqual(self.context.errors, [])

    def test_optional_failure_without_any_title_preserves_original_link(self):
        upstream = [document(URL, ""), RequestException("provider unavailable")]
        with patch("refill.utils.session.get", side_effect=upstream):
            result = self.apply(FillExternal(self.context), URL)
        self.assertEqual(result, URL)
        self.assertEqual(self.context.errors, [])

    def test_required_download_exception_still_reports_error(self):
        with patch(
            "refill.utils.session.get", side_effect=RequestException("download failed")
        ):
            result = self.apply(FillExternal(self.context), URL)
        self.assertEqual(result, URL)
        self.assertEqual(
            [error["type"] for error in self.context.errors], ["RequestException"]
        )

    def test_unexpected_optional_exception_still_reports_error(self):
        upstream = [document(URL, TITLE), RuntimeError("provider programming defect")]
        with patch("refill.utils.session.get", side_effect=upstream):
            result = self.apply(FillExternal(self.context), URL)
        self.assertEqual(result, URL)
        self.assertEqual(
            [error["type"] for error in self.context.errors], ["RuntimeError"]
        )

    def test_deprecated_archive_is_still_rejected_before_fetching(self):
        archive = "https://archive.today/example"
        with patch("refill.utils.session.get") as get:
            result = self.apply(FillExternal(self.context), archive)
        self.assertEqual(result, archive)
        get.assert_not_called()
        self.assertEqual(
            [error["type"] for error in self.context.errors], ["DeprecatedArchiveError"]
        )

    def test_homepage_redirect_is_still_reported(self):
        response = document("https://example.org/", "Generic homepage")
        with patch("refill.utils.session.get", return_value=response) as get:
            result = self.apply(FillExternal(self.context), URL)
        self.assertEqual(result, URL)
        get.assert_called_once()
        self.assertEqual(
            [error["type"] for error in self.context.errors], ["HomepageRedirectError"]
        )

    def test_one_optional_failure_does_not_prevent_other_link_repair(self):
        other = "https://example.org/other"
        text = f"{URL}, {other}"

        def fetch(url, *, stream=False):
            if stream:
                return document(url, TITLE if url == URL else "")
            if url.endswith("report"):
                raise RequestException("provider unavailable")
            response = Mock(status_code=200)
            response.json.return_value = [
                {"itemType": "webpage", "title": "Other title"}
            ]
            return response

        with patch("refill.utils.session.get", side_effect=fetch):
            result = self.apply(FillExternal(self.context), text)
        self.assertEqual(result, f"[{URL} {TITLE}], [{other} Other title]")
        self.assertEqual(self.context.errors, [])
