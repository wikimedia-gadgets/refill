import unittest
from unittest.mock import patch

from bs4 import BeautifulSoup
from refill.dataparsers import Citoid, Title
from refill.models import Citation

from ._helpers import parsed_citation


class TestUnicodeMetadata(unittest.TestCase):
    @patch("refill.dataparsers.citoid.session.get")
    def test_surrogates_are_rejected_without_losing_other_fields(self, get):
        get.return_value.status_code = 200
        for bad in ("Bad\ud800name", "Bad\udc00name", "Bad\ufffdname", "Bad\x00name"):
            with self.subTest(bad=bad):
                get.return_value.json.return_value = [
                    {
                        "itemType": "webpage",
                        "title": bad,
                        "author": [["Jane", bad]],
                        "publisher": "東京 😀",
                    }
                ]
                citation = parsed_citation("https://example.org/")
                Citoid().apply(citation)
                self.assertFalse(citation.title)
                self.assertFalse(citation.authors)
                self.assertEqual(citation.publisher, "東京 😀")

    @patch("refill.dataparsers.citoid.session.get")
    def test_valid_multibyte_metadata_is_not_normalized(self, get):
        get.return_value.status_code = 200
        title = "Cafe\u0301 東京 👩‍🔬"
        get.return_value.json.return_value = [{"itemType": "webpage", "title": title}]
        citation = parsed_citation("https://example.org/")
        Citoid().apply(citation)
        self.assertEqual(citation.title, title)

    def test_corrupt_html_title_is_not_used(self):
        citation = Citation()
        citation.raw["soup"] = BeautifulSoup(
            "<title>Bad\ufffdtitle</title>", "html.parser"
        )
        Title().apply(citation)
        self.assertFalse(citation.title)

    @patch("refill.dataparsers.citoid.session.get")
    def test_mixed_name_list_keeps_the_valid_names(self, get):
        get.return_value.status_code = 200
        get.return_value.json.return_value = [
            {
                "itemType": "webpage",
                "author": ["First", ["Bad", "\ud800"], ["Last", "Author"]],
                "editor": ["Bad\x00", "Valid editor"],
            }
        ]
        citation = parsed_citation("https://example.org/")
        Citoid().apply(citation)
        self.assertEqual(citation.authors, ["First", ["Last", "Author"]])
        self.assertEqual(citation.editors, ["Valid editor"])
