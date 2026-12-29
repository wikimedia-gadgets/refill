import unittest

from bs4 import BeautifulSoup
from refill.dataparsers import Title
from refill.models import Citation


class TestTitle(unittest.TestCase):
    def test_extracts_title(self):
        citation = Citation()
        citation.raw["soup"] = BeautifulSoup("<title> Article </title>", "html.parser")
        Title().apply(citation)
        self.assertEqual(citation.title, "Article")

    def test_missing_title_preserves_existing_title(self):
        citation = Citation(title="Existing")
        citation.raw["soup"] = BeautifulSoup("<p>text</p>", "html.parser")
        Title().apply(citation)
        self.assertEqual(citation.title, "Existing")

    def test_missing_soup_is_ignored(self):
        citation = Citation()
        self.assertIs(Title().apply(citation), citation)

    def test_does_not_overwrite_original_title_or_use_empty_html(self):
        citation = Citation(title="Editor title")
        citation.raw["soup"] = BeautifulSoup("<title>Alternate</title>", "html.parser")
        self.assertEqual(Title().apply(citation).title, "Editor title")
        empty = Citation()
        empty.raw["soup"] = BeautifulSoup("<title></title>", "html.parser")
        self.assertFalse(Title().apply(empty).title)
