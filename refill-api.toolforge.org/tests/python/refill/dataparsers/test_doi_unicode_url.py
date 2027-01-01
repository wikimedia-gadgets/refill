import unittest
from unittest.mock import patch
from urllib.parse import unquote, urlsplit

from refill.dataparsers import DOI
from refill.models import Citation
from requests import Request


class TestDOIUnicodeURL(unittest.TestCase):
    @patch("refill.dataparsers.doi.session.get")
    def test_raw_identifier_is_preserved_in_request_path(self, get):
        get.return_value.status_code = 404
        for doi in (
            "10.1234/東京#x?y%20+z",
            "10.1234/Café",
            "10.1234/a/../b",
            "10.1234/..",
        ):
            with self.subTest(doi=doi):
                DOI().apply(Citation(doi=doi))
                request = Request("GET", get.call_args.args[0]).prepare()
                parts = urlsplit(request.url)
                self.assertEqual(unquote(parts.path[1:]), doi)
                self.assertFalse(parts.query)
                self.assertFalse(parts.fragment)
