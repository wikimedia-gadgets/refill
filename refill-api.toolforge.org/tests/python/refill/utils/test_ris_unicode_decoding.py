import unittest

from refill.utils.encoding import decode_ris
from requests import Response
from requests.utils import get_encoding_from_headers


class TestRISUnicodeDecoding(unittest.TestCase):
    def response(self, data, content_type):
        response = Response()
        response._content = data
        response.headers["Content-Type"] = content_type
        response.encoding = get_encoding_from_headers(response.headers)
        return response

    def test_bom_decoding(self):
        text = "TI  - Café 東京 😀\nAU  - Muñoz, Ana\nER  -"
        for encoding in ("utf-8-sig", "utf-16", "utf-32"):
            with self.subTest(encoding=encoding):
                response = self.response(
                    text.encode(encoding), "text/plain; charset=iso-8859-1"
                )
                self.assertEqual(decode_ris(response), text)

    def test_malformed_utf8_is_not_mojibake(self):
        for content_type in ("text/plain", "text/plain; charset=utf-8"):
            with self.subTest(content_type=content_type):
                response = self.response(b"TI  - Caf\xc3\xa9\xff", content_type)
                self.assertEqual(decode_ris(response), "")

    def test_valid_legacy_and_unknown_label(self):
        text = "TI  - Café — science"
        for encoding, label in (("cp1252", "windows-1252"), ("utf-8", "unknown")):
            with self.subTest(encoding=encoding):
                response = self.response(
                    text.encode(encoding), "text/plain; charset=" + label
                )
                self.assertEqual(decode_ris(response), text)

    def test_replacement_character_and_unlabelled_utf16_are_rejected(self):
        for data in ("TI  - Bad\ufffdname".encode(), "TI  - X".encode("utf-16-le")):
            with self.subTest(data=data):
                self.assertEqual(decode_ris(self.response(data, "text/plain")), "")
