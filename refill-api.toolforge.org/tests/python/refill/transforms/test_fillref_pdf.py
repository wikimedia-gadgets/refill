from unittest.mock import Mock, patch

from refill.dataparsers import Citoid, DetectDeadLink, Download, ParseURL, Title
from refill.models import Citation
from refill.transforms import FillRef
from refill.utils import Parser, Utils
from requests import RequestException, Response

from ._helpers import ContextTestCase

DOC_URL = "https://example.org/medal-results.pdf"


class TestFillRefPdf(ContextTestCase):
    def fill_pdf(self, reference, content_type, citoid, final_url=DOC_URL, extra=()):
        document = Mock(
            status_code=200,
            url=final_url,
            headers={"Content-Type": content_type},
            content=b"%PDF-1.7" if content_type != "text/html" else b"<html></html>",
        )
        document.raw.read.return_value = document.content
        chain = [ParseURL(), Download(), DetectDeadLink(), Title(), Citoid(), *extra]
        with (
            patch("refill.transforms.fillref.DefaultChain", chain),
            patch("refill.utils.session.get", side_effect=[document, citoid]),
        ):
            result = self.apply(FillRef(self.context), reference)
        return result, document

    @staticmethod
    def provider(title):
        response = Mock(status_code=200)
        response.json.return_value = [{"itemType": "webpage", "title": title}]
        return response

    def test_header_only_download(self):
        response = Mock(
            status_code=200,
            url=DOC_URL,
            headers={"Content-Type": "Application/PDF; charset=binary"},
        )
        citation = Citation(url="https://example.org/redirect")
        with (
            patch("refill.dataparsers.download.session.get", return_value=response),
            patch("refill.dataparsers.download.BeautifulSoup") as parse_html,
        ):
            Download().apply(citation)
        self.assertEqual(citation.raw["pdf_urls"], (citation.url, DOC_URL))
        self.assertEqual(citation.raw["downloaded_urls"], (citation.url, DOC_URL))
        self.assertIs(citation.raw["downloaded"], response)
        self.assertNotIn("soup", citation.raw)
        response.close.assert_called_once()
        response.raw.read.assert_not_called()
        parse_html.assert_not_called()

    def test_untitled_pdf_preserves_reference_and_annotation(self):
        reference = f"<ref>{DOC_URL} {{{{Bare URL PDF|date=October 2026}}}}</ref>"
        result, document = self.fill_pdf(
            reference, "application/pdf", Mock(status_code=503)
        )
        self.assertEqual(Utils.unmarkWikicode(result), reference)
        self.assertIn("RFLe", result)
        self.assertEqual(self.context.errors[-1]["type"], "MissingPdfTitleError")
        self.assertEqual(self.context.changes, [])
        document.raw.read.assert_not_called()

    def test_citoid_415_identifies_pdf_without_pdf_download_header(self):
        reference = f"<ref>{DOC_URL}</ref>"
        unsupported = Mock(status_code=415)
        unsupported.json.return_value = {
            "contentType": "Application/PDF; charset=binary"
        }
        result, _ = self.fill_pdf(reference, "application/octet-stream", unsupported)
        self.assertEqual(Utils.unmarkWikicode(result), reference)
        self.assertEqual(self.context.errors[-1]["type"], "MissingPdfTitleError")

    def test_pdf_preserves_authored_title(self):
        result, _ = self.fill_pdf(
            f"<ref>[{DOC_URL} Official results]</ref>",
            "application/pdf",
            self.provider("Title from provider"),
        )
        self.assertEqual(
            Utils.unmarkWikicode(result),
            f"<ref>{{{{Cite web|url={DOC_URL}|title=Official results}}}}</ref>",
        )
        self.assertEqual(self.context.errors, [])

    def test_pdf_uses_provider_title_and_removes_resolved_annotation(self):
        result, _ = self.fill_pdf(
            f"<ref>{DOC_URL} {{{{Bare URL PDF}}}}</ref>",
            "application/pdf",
            self.provider("Title from provider"),
        )
        self.assertEqual(
            Utils.unmarkWikicode(result),
            f"<ref>{{{{Cite web|url={DOC_URL}|title=Title from provider}}}}</ref>",
        )
        self.assertEqual(self.context.errors, [])

    def test_pdf_suffix_alone_is_not_evidence(self):
        reference = f"<ref>{DOC_URL}</ref>"
        result, _ = self.fill_pdf(reference, "text/html", Mock(status_code=503))
        self.assertEqual(Utils.unmarkWikicode(result), reference)
        self.assertEqual(self.context.errors[-1]["type"], "NoTitleError")

    def test_other_or_malformed_415_is_not_pdf(self):
        for details in ({"contentType": "image/png"}, {"contentType": []}, [], None):
            with self.subTest(details=details):
                response = Mock(status_code=415)
                if details is None:
                    response.json.side_effect = ValueError("Invalid JSON")
                else:
                    response.json.return_value = details
                citation = Citation(url=DOC_URL)
                ParseURL().apply(citation)
                with patch(
                    "refill.dataparsers.citoid.session.get", return_value=response
                ):
                    Citoid().apply(citation)
                self.assertNotIn("pdf_urls", citation.raw)

    def test_redirect_to_pdf_at_root_is_not_homepage_redirect(self):
        reference = "<ref>https://example.org/download</ref>"
        result, _ = self.fill_pdf(
            reference,
            "application/pdf",
            Mock(status_code=503),
            final_url="https://documents.example.org/",
        )
        self.assertEqual(Utils.unmarkWikicode(result), reference)
        self.assertEqual(self.context.errors[-1]["type"], "MissingPdfTitleError")

    def test_changed_source_does_not_inherit_pdf_diagnostic(self):
        class ChangeSource:
            def apply(self, citation):
                citation.url = "https://example.org/other"
                return citation

        reference = f"<ref>{DOC_URL}</ref>"
        result, _ = self.fill_pdf(
            reference,
            "application/pdf",
            Mock(status_code=503),
            extra=(ChangeSource(),),
        )
        self.assertEqual(Utils.unmarkWikicode(result), reference)
        self.assertEqual(self.context.errors[-1]["type"], "NoTitleError")

    def test_pdf_annotation_parser_accepts_only_supported_shape(self):
        for annotation in ("{{Bare URL PDF}}", "{{bare URL PDF|date=October 2026}}"):
            with self.subTest(annotation=annotation):
                self.assertEqual(Parser.parse(f"{DOC_URL} {annotation}").url, DOC_URL)
        for annotation in (
            "{{Bare URL PDF|unknown=keep me}}",
            "{{Bare URL PDF|date=x|date=y}}",
            "{{Bare URL PDF}}{{Bare URL PDF}}",
            "{{Bare URL PDF}}{{Subscription required}}",
        ):
            with self.subTest(annotation=annotation):
                self.assertFalse(Parser.parse(f"{DOC_URL} {annotation}"))
        self.assertFalse(Parser.parse("{{Cite journal|doi=10.1/test}}{{Bare URL PDF}}"))

    def test_optional_provider_failure_preserves_pdf_evidence(self):
        reference = f"<ref>{DOC_URL}</ref>"
        result, _ = self.fill_pdf(
            reference, "application/pdf", RequestException("Citoid unavailable")
        )
        self.assertEqual(Utils.unmarkWikicode(result), reference)
        self.assertEqual(self.context.errors[-1]["type"], "MissingPdfTitleError")

    def test_optional_provider_failure_preserves_authored_pdf_title(self):
        result, _ = self.fill_pdf(
            f"<ref>[{DOC_URL} Official results]</ref>",
            "application/pdf",
            RequestException("Citoid unavailable"),
        )
        self.assertEqual(
            Utils.unmarkWikicode(result),
            f"<ref>{{{{Cite web|url={DOC_URL}|title=Official results}}}}</ref>",
        )
        self.assertEqual(self.context.errors, [])

    def test_later_provider_can_supply_missing_pdf_title(self):
        class LaterProvider:
            def apply(self, citation):
                citation.title = "Later provider title"

        result, _ = self.fill_pdf(
            f"<ref>{DOC_URL}</ref>",
            "application/pdf",
            Mock(status_code=503),
            extra=(LaterProvider(),),
        )
        self.assertEqual(
            Utils.unmarkWikicode(result),
            f"<ref>{{{{Cite web|url={DOC_URL}|title=Later provider title}}}}</ref>",
        )
        self.assertEqual(self.context.errors, [])

    def test_authored_pdf_title_survives_later_enrichment(self):
        class LaterProvider:
            def apply(self, citation):
                citation.title = "Different title"

        result, _ = self.fill_pdf(
            f"<ref>[{DOC_URL} Official results]</ref>",
            "application/pdf",
            self.provider("Provider title"),
            extra=(LaterProvider(),),
        )
        self.assertEqual(
            Utils.unmarkWikicode(result),
            f"<ref>{{{{Cite web|url={DOC_URL}|title=Official results}}}}</ref>",
        )
        self.assertEqual(self.context.errors, [])

    def test_pdf_missing_archive_date_still_reports_archive_error(self):
        reference = (
            f"<ref>[{DOC_URL} Official results] "
            "{{Webarchive|url=https://web.archive.org/example}}</ref>"
        )
        result, _ = self.fill_pdf(reference, "application/pdf", Mock(status_code=503))
        self.assertEqual(Utils.unmarkWikicode(result), reference)
        self.assertEqual(self.context.errors[-1]["type"], "MissingArchiveDateError")

    def test_unresolved_pdf_keeps_page_cleanup_banner(self):
        reference = f"{{{{Bare URLs}}}} <ref>{DOC_URL} {{{{Bare URL PDF}}}}</ref>"
        result, _ = self.fill_pdf(reference, "application/pdf", Mock(status_code=503))
        self.assertEqual(Utils.unmarkWikicode(result), reference)
        self.assertEqual(self.context.errors[-1]["type"], "MissingPdfTitleError")

    def test_annotation_alone_is_not_pdf_evidence(self):
        reference = f"<ref>{DOC_URL} {{{{Bare URL PDF}}}}</ref>"
        result, _ = self.fill_pdf(reference, "text/html", Mock(status_code=503))
        self.assertEqual(Utils.unmarkWikicode(result), reference)
        self.assertEqual(self.context.errors[-1]["type"], "NoTitleError")

    @staticmethod
    def json_response(status, body):
        response = Response()
        response.status_code = status
        response.headers["Content-Type"] = "application/json"
        response._content = body
        response._content_consumed = True
        return response

    def test_invalid_json_preserves_confirmed_pdf(self):
        for status in (200, 415):
            for body in (
                b"",
                b"{",
                b"<html>error</html>",
                b"\xff",
                b"[" * 2000 + b"]" * 2000,
            ):
                with self.subTest(status=status, body=body[:10]):
                    reference = f"<ref>{DOC_URL}</ref>"
                    before = len(self.context.errors)
                    result, _ = self.fill_pdf(
                        reference, "application/pdf", self.json_response(status, body)
                    )
                    self.assertEqual(Utils.unmarkWikicode(result), reference)
                    self.assertEqual(len(self.context.errors), before + 1)
                    self.assertEqual(
                        self.context.errors[-1]["type"], "MissingPdfTitleError"
                    )

    def test_malformed_success_payloads_do_not_supply_a_title(self):
        for payload in (
            None,
            False,
            1,
            "PDF",
            {},
            [],
            [None],
            [{}],
            [{"itemType": [], "title": "Invalid"}],
            {"contentType": "application/pdf"},
        ):
            with self.subTest(payload=payload):
                response = Mock(status_code=200)
                response.json.return_value = payload
                result, _ = self.fill_pdf(
                    f"<ref>{DOC_URL}</ref>", "application/pdf", response
                )
                self.assertIn("RFLe", result)
                self.assertEqual(
                    self.context.errors[-1]["type"], "MissingPdfTitleError"
                )
                self.assertEqual(self.context.changes, [])

    def test_invalid_provider_titles_do_not_remove_annotation(self):
        reference = f"<ref>{DOC_URL} {{{{Bare URL PDF}}}}</ref>"
        for title in (
            None,
            0,
            True,
            [],
            ["Title"],
            {},
            "",
            "  ",
            DOC_URL,
            "View PDF",
            "404 Not Found",
            "{{Broken}}",
            "Bad\ufffdtitle",
        ):
            with self.subTest(title=title):
                result, _ = self.fill_pdf(
                    reference, "application/pdf", self.provider(title)
                )
                self.assertEqual(Utils.unmarkWikicode(result), reference)
                self.assertIn("RFLe", result)
                self.assertEqual(
                    self.context.errors[-1]["type"], "MissingPdfTitleError"
                )

    def test_invalid_media_types_do_not_trigger_pdf_handling(self):
        for value in (
            None,
            False,
            0,
            [],
            {},
            b"application/pdf",
            "",
            "application/pdfx",
            "application/pdf, text/html",
            "text/html; name=application/pdf",
            "application/pdf\n",
            "application/pdf;\x00",
        ):
            with self.subTest(value=value):
                response = Mock(status_code=415)
                response.json.return_value = {"contentType": value}
                reference = f"<ref>{DOC_URL}</ref>"
                result, document = self.fill_pdf(reference, value, response)
                self.assertEqual(Utils.unmarkWikicode(result), reference)
                self.assertEqual(self.context.errors[-1]["type"], "NoTitleError")
                document.close.assert_called_once()
                document.raw.read.assert_called_once()

    def test_non_success_source_does_not_establish_pdf_or_access(self):
        for status in (204, 206, 301, 403, 404, 415, 429, 500, 503):
            with self.subTest(status=status):
                response = Mock(
                    status_code=status, headers={"Content-Type": "application/pdf"}
                )
                citation = Citation(url=DOC_URL)
                with patch("refill.utils.session.get", return_value=response):
                    Download().apply(citation)
                self.assertEqual(citation.raw, {})
                response.close.assert_called_once()
                response.raw.read.assert_not_called()

    def test_unrelated_provider_status_never_reads_json(self):
        for status in (204, 301, 400, 403, 404, 429, 500, 503):
            with self.subTest(status=status):
                response = Mock(status_code=status)
                response.json.return_value = {"contentType": "application/pdf"}
                citation = Citation(url=DOC_URL)
                ParseURL().apply(citation)
                with patch("refill.utils.session.get", return_value=response):
                    Citoid().apply(citation)
                response.json.assert_not_called()
                self.assertNotIn("pdf_urls", citation.raw)

    def test_repeated_415_preserves_redirect_and_does_not_duplicate_urls(self):
        citation = Citation(url=DOC_URL)
        ParseURL().apply(citation)
        urls = (DOC_URL, "https://example.org/final")
        citation.raw["pdf_urls"] = urls
        response = self.json_response(
            415, b'{"contentType":" Application/PDF ; version=1.7"}'
        )
        with patch("refill.utils.session.get", return_value=response):
            for _ in range(2):
                Citoid().apply(citation)
        self.assertEqual(citation.raw["pdf_urls"], urls)
        self.assertNotIn("downloaded_urls", citation.raw)

    def test_citoid_only_pdf_does_not_claim_a_download(self):
        citation = Citation(url=DOC_URL)
        ParseURL().apply(citation)
        response = self.json_response(415, b'{"contentType":"application/pdf"}')
        with patch("refill.utils.session.get", return_value=response):
            Citoid().apply(citation)
        self.assertEqual(citation.raw["pdf_urls"], (DOC_URL,))
        self.assertNotIn("downloaded", citation.raw)
        self.assertNotIn("downloaded_urls", citation.raw)

    def test_html_redirect_to_root_still_reports_homepage(self):
        reference = f"<ref>{DOC_URL}</ref>"
        provider = self.provider("Misleading title")
        result, _ = self.fill_pdf(
            reference, "text/html", provider, final_url="https://example.org/"
        )
        self.assertEqual(Utils.unmarkWikicode(result), reference)
        self.assertEqual(self.context.errors[-1]["type"], "HomepageRedirectError")
        provider.json.assert_not_called()

    def test_unexpected_provider_exception_is_reported(self):
        reference = f"<ref>{DOC_URL} {{{{Bare URL PDF}}}}</ref>"
        response = Mock(status_code=415)
        response.json.side_effect = RuntimeError("unexpected provider failure")
        result, _ = self.fill_pdf(reference, "application/pdf", response)
        self.assertEqual(Utils.unmarkWikicode(result), reference)
        self.assertEqual(self.context.errors[-1]["type"], "RuntimeError")
        self.assertEqual(self.context.changes, [])

    def test_required_download_failure_is_not_a_pdf_diagnostic(self):
        reference = f"<ref>{DOC_URL} {{{{Bare URL PDF}}}}</ref>"
        with patch("refill.utils.session.get", side_effect=RequestException("offline")):
            result = self.apply(FillRef(self.context), reference)
        self.assertEqual(Utils.unmarkWikicode(result), reference)
        self.assertEqual(self.context.errors[-1]["type"], "RequestException")

    def test_nested_annotation_content_is_preserved_without_fetching(self):
        for value in (
            "{{Keep me}}",
            "<!--editor note-->",
            "[[Article]]",
            "https://example.org/other",
        ):
            with self.subTest(value=value):
                reference = f"<ref>{DOC_URL} {{{{Bare URL PDF|date={value}}}}}</ref>"
                with patch("refill.utils.session.get") as get:
                    result = self.apply(FillRef(self.context), reference)
                get.assert_not_called()
                self.assertEqual(result, reference)
                self.assertEqual(self.context.errors, [])

    def test_mixed_page_with_real_parser_chain(self):
        missing = f"<ref>{DOC_URL} {{{{Bare URL PDF}}}}</ref>"
        good = "https://example.org/good"

        def fetch(url, *, stream=False):
            if stream:
                return Mock(
                    status_code=200,
                    url=url,
                    headers={"Content-Type": "application/pdf"},
                )
            if "good" in url:
                return self.provider("Résumé – 日本語")
            return self.json_response(415, b"{")

        with patch("refill.utils.session.get", side_effect=fetch):
            result = self.apply(FillRef(self.context), missing + f"<ref>{good}</ref>")
        self.assertEqual(
            Utils.unmarkWikicode(result),
            missing + f"<ref>{{{{Cite web|url={good}|title=Résumé – 日本語}}}}</ref>",
        )
        self.assertEqual(len(self.context.changes), 1)
        self.assertEqual(
            [e["type"] for e in self.context.errors], ["MissingPdfTitleError"]
        )
