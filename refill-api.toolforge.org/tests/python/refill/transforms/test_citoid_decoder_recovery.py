from unittest.mock import Mock, patch

from refill.dataparsers import Citoid, Download, ParseURL, Title
from refill.models import Citation
from refill.transforms import FillRef
from refill.utils import Utils
from requests import Response

from ._helpers import ContextTestCase

URL = "https://example.org/article"
HTML_TITLE = "Earlier publisher title"


def document(url, title=HTML_TITLE):
    body = f"<title>{title}</title>".encode("utf-8") if title else b"<html></html>"
    response = Mock(
        status_code=200, url=url, headers={"Content-Type": "text/html"}, content=body
    )
    response.raw.read.return_value = body
    return response


def provider_response(*, error=None, title=None, status=200):
    response = Mock(status_code=status)
    if error is not None:
        response.json.side_effect = error
    else:
        response.json.return_value = [{"itemType": "webpage", "title": title}]
    return response


class TestCitoidDecoderRecovery(ContextTestCase):
    def test_decoder_recursion_error_preserves_existing_derived_metadata(self):
        citation = Citation(url=URL)
        citation.freezeOriginal()
        ParseURL().apply(citation)
        citation.title = HTML_TITLE
        citation.authors = ["Earlier author"]
        citation.publisher = "Earlier publisher"

        response = provider_response(error=RecursionError("JSON nesting limit"))
        with patch("refill.utils.session.get", return_value=response):
            result = Citoid().apply(citation)

        self.assertIs(result, citation)
        self.assertEqual(result.title, HTML_TITLE)
        self.assertEqual(result.authors, ["Earlier author"])
        self.assertEqual(result.publisher, "Earlier publisher")
        response.json.assert_called_once_with()

    def test_decoder_failure_leaves_titleless_citation_unchanged(self):
        for error in (
            RecursionError("JSON nesting limit"),
            ValueError("malformed JSON"),
        ):
            with self.subTest(error=type(error).__name__):
                citation = Citation(url=URL)
                citation.freezeOriginal()
                ParseURL().apply(citation)
                response = provider_response(error=error)
                with patch("refill.utils.session.get", return_value=response):
                    self.assertIs(Citoid().apply(citation), citation)
                self.assertFalse(citation.title)
                self.assertEqual(citation.type, "webpage")

    def test_invalid_json_and_invalid_response_shapes_remain_nonfatal(self):
        for body in (
            b"",
            b"{",
            b"<html>error</html>",
            b"null",
            b"false",
            b"42",
            b"[]",
            b"[null]",
            b"{}",
            b'[{"itemType": []}]',
        ):
            with self.subTest(body=body):
                response = Response()
                response.status_code = 200
                response._content = body
                response._content_consumed = True
                citation = Citation(url=URL)
                citation.freezeOriginal()
                ParseURL().apply(citation)
                citation.title = HTML_TITLE
                with patch("refill.utils.session.get", return_value=response):
                    self.assertIs(Citoid().apply(citation), citation)
                self.assertEqual(citation.title, HTML_TITLE)

    def test_non_success_statuses_do_not_decode_json(self):
        for status in (204, 206, 301, 400, 403, 404, 415, 429, 500, 503):
            with self.subTest(status=status):
                citation = Citation(url=URL, title=HTML_TITLE)
                citation.freezeOriginal()
                ParseURL().apply(citation)
                response = provider_response(
                    status=status, error=RecursionError("unused")
                )
                with patch("refill.utils.session.get", return_value=response):
                    self.assertIs(Citoid().apply(citation), citation)
                response.json.assert_not_called()
                self.assertEqual(citation.title, HTML_TITLE)

    def test_unexpected_decoder_error_is_not_suppressed(self):
        citation = Citation(url=URL)
        citation.freezeOriginal()
        ParseURL().apply(citation)
        response = provider_response(error=RuntimeError("unexpected failure"))
        with patch("refill.utils.session.get", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "unexpected failure"):
                Citoid().apply(citation)

    def test_recursion_error_outside_json_decoder_is_not_suppressed(self):
        citation = Citation(url=URL)
        citation.freezeOriginal()
        ParseURL().apply(citation)
        with patch(
            "refill.utils.session.get", side_effect=RecursionError("other failure")
        ):
            with self.assertRaisesRegex(RecursionError, "other failure"):
                Citoid().apply(citation)

    def test_fillref_keeps_html_title_after_decoder_failure(self):
        reference = f"<ref>{URL}</ref>"
        upstream = [
            document(URL),
            provider_response(error=RecursionError("JSON nesting limit")),
        ]
        with patch("refill.utils.session.get", side_effect=upstream):
            result = self.apply(FillRef(self.context), reference)
        self.assertEqual(
            Utils.unmarkWikicode(result),
            f"<ref>{{{{Cite web|url={URL}|title={HTML_TITLE}}}}}</ref>",
        )
        self.assertEqual(self.context.errors, [])
        self.assertEqual(len(self.context.changes), 1)

    def test_fillref_continues_to_later_metadata_stage(self):
        reference = f"<ref>{URL}</ref>"
        chain = [ParseURL(), Download(), Citoid(), Title()]
        upstream = [
            document(URL),
            provider_response(error=RecursionError("JSON nesting limit")),
        ]
        with (
            patch("refill.utils.session.get", side_effect=upstream),
            patch("refill.transforms.fillref.DefaultChain", chain),
        ):
            result = self.apply(FillRef(self.context), reference)
        self.assertIn(f"title={HTML_TITLE}", Utils.unmarkWikicode(result))
        self.assertEqual(self.context.errors, [])

    def test_fillref_without_other_title_reports_no_title(self):
        reference = f"<ref>{URL}</ref>"
        upstream = [
            document(URL, ""),
            provider_response(error=RecursionError("JSON nesting limit")),
        ]
        with patch("refill.utils.session.get", side_effect=upstream):
            result = self.apply(FillRef(self.context), reference)
        self.assertEqual(Utils.unmarkWikicode(result), reference)
        self.assertEqual(
            [item["type"] for item in self.context.errors], ["NoTitleError"]
        )
        self.assertEqual(self.context.changes, [])

    def test_other_citation_can_still_use_citoid_metadata(self):
        other = "https://example.org/other"
        text = f"<ref>{URL}</ref> and <ref>{other}</ref>"

        def fetch(url, *, stream=False):
            if stream:
                return document(url, HTML_TITLE if url == URL else "")
            if url.endswith("article"):
                return provider_response(error=RecursionError("JSON nesting limit"))
            return provider_response(title="Other provider title")

        with patch("refill.utils.session.get", side_effect=fetch):
            result = self.apply(FillRef(self.context), text)
        self.assertEqual(
            Utils.unmarkWikicode(result),
            f"<ref>{{{{Cite web|url={URL}|title={HTML_TITLE}}}}}</ref> and <ref>{{{{Cite web|url={other}|title=Other provider title}}}}</ref>",
        )
        self.assertEqual(len(self.context.changes), 2)
        self.assertEqual(self.context.errors, [])
