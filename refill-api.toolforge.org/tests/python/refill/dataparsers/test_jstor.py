import unittest
from types import SimpleNamespace
from unittest.mock import patch

from refill.dataparsers import JSTOR

from ._helpers import parsed_citation


class TestJSTOR(unittest.TestCase):
    @patch("refill.dataparsers.jstor.session.get")
    def test_stable_url_fetches_ris_and_sets_derived_type(self, get):
        get.return_value = SimpleNamespace(status_code=200, headers={}, content=b"RIS")
        citation = parsed_citation("https://www.jstor.org/stable/123")
        JSTOR().apply(citation)
        get.assert_called_once_with("https://www.jstor.org/citation/ris/123")
        self.assertEqual(citation.raw["ris"], "RIS")
        self.assertEqual(citation.type, "journalArticle")

    @patch("refill.dataparsers.jstor.session.get")
    def test_original_type_is_preserved(self, get):
        get.return_value = SimpleNamespace(status_code=404)
        citation = parsed_citation("https://jstor.org/stable/123")
        citation.type = "bookSection"
        JSTOR().apply(citation)
        self.assertEqual(citation.type, "bookSection")
        self.assertNotIn("ris", citation.raw)

    @patch("refill.dataparsers.jstor.session.get")
    def test_non_stable_url_is_ignored(self, get):
        JSTOR().apply(parsed_citation("https://jstor.org/other/123"))
        get.assert_not_called()
