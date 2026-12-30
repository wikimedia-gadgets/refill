from io import BytesIO
from unittest import TestCase
from unittest.mock import patch

from refill.dataparsers import DOI, JSTOR, NCBI, RIS, Download, Title
from refill.models import Citation
from refill.utils.encoding import declared_charset, decode_ris
from requests import Response
from urllib3 import HTTPResponse

from ._helpers import parsed_citation


def make_response(content_type, body, encoding="ISO-8859-1"):
    response = Response()
    response.status_code = 200
    response.url = "https://example.org/article"
    response.headers["Content-Type"] = content_type
    response.encoding = encoding
    response.raw = HTTPResponse(body=BytesIO(body), preload_content=False)
    response._content = body
    response._content_consumed = True
    return response


class TestContentTypeResilience(TestCase):
    def test_non_string_content_types_are_ignored(self):
        for value in (
            None,
            0,
            True,
            [],
            ["text/html", "charset=utf-8"],
            {},
            {"charset": "windows-1252"},
            b"text/html; charset=windows-1252",
        ):
            with self.subTest(value=value):
                self.assertIsNone(declared_charset(make_response(value, b"")))

    def test_missing_empty_or_unusable_charset_is_ignored(self):
        for content_type in (
            "",
            "text/plain",
            "text/plain; charset",
            "text/plain; charset=",
            'text/plain; charset=""',
            'text/plain; charset="   "',
            'text/plain; charset="utf-8',
            "text/plain; charset=unknown-codec",
            "text/plain; charset=café",
            "text/plain; charset=rot_13",
            "text/plain; charset=base64_codec",
            "text/plain; charset=hex_codec",
        ):
            with self.subTest(content_type=content_type):
                self.assertIsNone(declared_charset(make_response(content_type, b"")))

    def test_malformed_controls_and_extended_parameters_are_ignored(self):
        for content_type in (
            "text/plain; charset=utf-8\x00",
            "text/plain; charset=windows-1252\r\n",
            "text/plain; charset=utf-8\x01",
            "text/plain; charset=utf-8\x7f",
            "text/plain; charset=\ud800",
            "text/plain; charset*=us-ascii''utf-8%00",
        ):
            with self.subTest(content_type=content_type):
                self.assertIsNone(declared_charset(make_response(content_type, b"")))

    def test_missing_header_returns_none(self):
        response = Response()
        self.assertIsNone(declared_charset(response))

    def test_valid_http_charsets_are_preserved(self):
        for content_type, expected in (
            ("text/html; charset=UTF-8", "utf-8"),
            ('text/html; charset="Windows-1252"', "windows-1252"),
            ("text/html;\tcharset=shift_jis", "shift_jis"),
            ("text/html; charset=ISO-8859-1", "iso-8859-1"),
            ("text/html; charset=utf-16", "utf-16"),
            ("text/html; charset=utf-32", "utf-32"),
            ("text/html; charset*=utf-8''utf-8", "utf-8"),
        ):
            with self.subTest(content_type=content_type):
                self.assertEqual(
                    declared_charset(make_response(content_type, b"")), expected
                )

    def test_invalid_charset_falls_back_to_utf8_for_ris(self):
        text = "TI  - Café 東京 🚀\nAU  - Muñoz, Ana\nER  - "
        for header in (
            "text/plain; charset=unknown-codec",
            "text/plain; charset=utf-8\x00",
            "text/plain; charset=\ud800",
            "text/plain; charset=rot_13",
            b"text/plain; charset=windows-1252",
        ):
            with self.subTest(header=header):
                response = make_response(header, text.encode("utf-8"))
                self.assertEqual(decode_ris(response), text)

    def test_invalid_header_uses_html_in_document_charset(self):
        title = "東京の科学"
        body = f'<meta charset="shift_jis"><title>{title}</title>'.encode("shift_jis")
        for header in (
            "text/html; charset=unknown-codec",
            "text/html; charset=utf-8\x00",
            "text/html; charset=\ud800",
            b"text/html; charset=windows-1252",
            None,
        ):
            with self.subTest(header=header):
                citation = Citation(url="https://example.org/article")
                response = make_response(header, body)
                with patch("refill.utils.session.get", return_value=response):
                    Download().apply(citation)
                Title().apply(citation)
                self.assertEqual(citation.title, title)

    def test_ris_providers_recover_from_invalid_http_charset(self):
        ris = "TI  - Café 東京 🚀\nAU  - Muñoz, Ana\nER  - "
        for provider in (DOI, NCBI, JSTOR):
            for header in (
                "text/plain; charset=unknown-codec",
                "text/plain; charset=utf-8\x00",
                "text/plain; charset=\ud800",
            ):
                with self.subTest(provider=provider.__name__, header=header):
                    if provider is DOI:
                        citation = Citation(doi="10.1234/example")
                    elif provider is NCBI:
                        citation = Citation(pmid="12345")
                    else:
                        citation = parsed_citation("https://www.jstor.org/stable/123")
                    response = make_response(header, ris.encode("utf-8"))
                    with patch("refill.utils.session.get", return_value=response):
                        provider().apply(citation)
                    RIS().apply(citation)
                    self.assertEqual(citation.title, "Café 東京 🚀")
                    self.assertEqual(citation.authors, ["Muñoz, Ana"])
