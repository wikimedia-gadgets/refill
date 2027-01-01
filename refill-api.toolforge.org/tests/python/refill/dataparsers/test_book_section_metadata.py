import unittest
from unittest.mock import Mock, patch

from refill.dataparsers import RIS, Citoid, ParseURL
from refill.formatters import CiteTemplate
from refill.models import Citation
from refill.transforms import FillExternal

from ._helpers import parsed_citation


class TestBookSectionMetadata(unittest.TestCase):
    def setUp(self):
        self.citation = parsed_citation("https://example.org/chapter")
        self.citation.freezeOriginal()
        self.ctx = Mock()
        self.ctx.getPage.return_value = False
        self.ctx.getDateFormat.return_value = False

    def enrich(self, **fields):
        data = {"itemType": "bookSection", "title": "Chapter A", **fields}
        with patch("refill.dataparsers.citoid.session.get") as get:
            get.return_value.status_code = 200
            get.return_value.json.return_value = [data]
            Citoid().apply(self.citation)

    def test_book_and_chapter_survive_ris(self):
        self.enrich(bookTitle="Book B")
        self.citation.raw["ris"] = "TI  - Chapter A\nER  -"
        RIS().apply(self.citation)
        self.assertEqual(self.citation.title, "Book B")
        self.assertEqual(self.citation.chapter, "Chapter A")
        result = CiteTemplate(self.ctx).format(self.citation)
        self.assertIn("|title=Book B|chapter=Chapter A", result)

    def test_missing_book_title_uses_web_fallback(self):
        self.enrich()
        self.assertEqual(self.citation.type, "webpage")
        self.assertEqual(self.citation.title, "Chapter A")
        self.assertFalse(self.citation.chapter)

    def test_valid_book_survives_invalid_chapter_and_ris(self):
        self.enrich(title="Log In", bookTitle="Book B")
        self.assertEqual(self.citation.type, "bookSection")
        self.assertEqual(self.citation.title, "Book B")
        self.assertFalse(self.citation.chapter)
        self.citation.raw["ris"] = "TI  - Chapter A\nER  -"
        RIS().apply(self.citation)
        self.assertEqual(self.citation.title, "Book B")
        result = CiteTemplate(self.ctx).format(self.citation)
        self.assertTrue(result.startswith("{{Cite book|"))
        self.assertIn("|title=Book B", result)
        self.assertNotIn("|chapter=", result)

    def test_invalid_titles_preserve_earlier_usable_title(self):
        self.citation.title = "Fetched title"
        self.enrich(title="Log In", bookTitle="Sign In")
        self.assertEqual(self.citation.type, "webpage")
        self.assertEqual(self.citation.title, "Fetched title")
        self.assertFalse(self.citation.chapter)

    def test_external_caption_uses_chapter(self):
        def enrich(citation):
            citation.title = "Book B"
            citation.chapter = "Chapter A"

        parser = Mock()
        parser.apply.side_effect = enrich
        with patch("refill.transforms.fillexternal.DefaultChain", [parser]):
            self.assertEqual(
                FillExternal(self.ctx)._fulfill(self.citation.url), "Chapter A"
            )

    def test_original_title_is_not_reclassified(self):
        # Use a fresh citation so the title is explicitly original.
        self.citation = Citation(url=self.citation.url, title="Editor title")
        ParseURL().apply(self.citation)
        self.citation.freezeOriginal()
        self.enrich(bookTitle="Book B")
        self.assertEqual(self.citation.title, "Editor title")
        self.assertFalse(self.citation.chapter)

    def test_existing_cite_book_gets_missing_book_and_chapter_fields(self):
        for fields in (
            {"bookTitle": "Provider book", "expected": "Provider book", "title": None},
            {
                "bookTitle": "Provider book",
                "expected": "Editor book",
                "title": "Editor book",
            },
            {"bookTitle": None, "expected": "Editor book", "title": "Editor book"},
        ):
            with self.subTest(fields=fields):
                self.citation = Citation(
                    type="manuscript", url="https://example.org/chapter"
                )
                if fields["title"]:
                    self.citation.title = fields["title"]
                ParseURL().apply(self.citation)
                self.citation.freezeOriginal()
                self.enrich(bookTitle=fields["bookTitle"])
                self.citation.raw["ris"] = "TI  - Chapter A\nER  -"
                RIS().apply(self.citation)
                self.assertEqual(
                    CiteTemplate(self.ctx).format(self.citation),
                    "{{Cite book|url=https://example.org/chapter|title="
                    + fields["expected"]
                    + "|chapter=Chapter A}}",
                )
