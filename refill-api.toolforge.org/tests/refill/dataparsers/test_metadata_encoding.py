from io import BytesIO
from unittest import TestCase
from unittest.mock import patch

from refill.dataparsers import DOI, JSTOR, NCBI, RIS, Download, Title
from refill.models import Citation
from requests import Response
from requests.utils import get_encoding_from_headers
from urllib3 import HTTPResponse

from ._helpers import parsed_citation


def response_with(content, content_type):
    response = Response()
    response.status_code = 200
    response.headers["Content-Type"] = content_type
    response.encoding = get_encoding_from_headers(response.headers)
    response.raw = HTTPResponse(body=BytesIO(content), preload_content=False)
    response._content = content
    return response


class TestMetadataEncoding(TestCase):
    def test_html_titles_respect_in_document_or_http_charset(self):
        for charset, text, content_type, meta in (
            ("utf-8", "Café 東京 🚀", "text/html", "utf-8"),
            ("shift_jis", "東京の科学", "text/html", "shift_jis"),
            ("windows-1252", "Café — science", "text/html; charset=windows-1252", ""),
        ):
            with self.subTest(charset=charset):
                document = f'<meta charset="{meta}"><title>{text}</title>'
                response = response_with(document.encode(charset), content_type)
                citation = Citation(url="https://example.org/")
                with patch("refill.utils.session.get", return_value=response):
                    Download().apply(citation)
                Title().apply(citation)
                self.assertEqual(citation.title, text)

    def test_ris_providers_preserve_unlabeled_utf8_titles_and_names(self):
        for parser, citation in (
            (DOI(), Citation(doi="10.1234/example")),
            (NCBI(), Citation(pmid="12345")),
            (JSTOR(), parsed_citation("https://www.jstor.org/stable/123")),
        ):
            with self.subTest(provider=type(parser).__name__):
                ris = "TI  - Café 東京 🚀\nAU  - Muñoz, Ana\nER  - "
                response = response_with(ris.encode("utf-8-sig"), "text/plain")
                with patch("refill.utils.session.get", return_value=response):
                    parser.apply(citation)
                RIS().apply(citation)
                self.assertEqual(citation.title, "Café 東京 🚀")
                self.assertEqual(citation.authors, ["Muñoz, Ana"])

    def test_ris_honors_explicit_legacy_charset(self):
        response = response_with(
            "TI  - Café — science".encode("windows-1252"),
            "text/plain; charset=windows-1252",
        )
        citation = Citation(doi="10.1234/example")
        with patch("refill.utils.session.get", return_value=response):
            DOI().apply(citation)
        RIS().apply(citation)
        self.assertEqual(citation.title, "Café — science")

    def test_codec_that_interprets_escapes_is_not_a_ris_charset(self):
        from refill.utils.encoding import decode_ris
        from requests import Response

        response = Response()
        response.headers["Content-Type"] = "text/plain; charset=unicode_escape"
        response._content = rb"TI  - A literal \u0061"
        self.assertEqual(decode_ris(response), "")
