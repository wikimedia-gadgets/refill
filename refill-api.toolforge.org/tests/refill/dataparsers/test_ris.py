import unittest
from unittest.mock import Mock, patch

from bs4 import BeautifulSoup
from refill.dataparsers import RIS, Citoid, ParseURL, Title
from refill.dataparsers.enrichment import enrich_reference
from refill.formatters import CiteTemplate
from refill.models import Citation
from refill.utils import Parser


class TestRIS(unittest.TestCase):
    def test_maps_fields_and_multiple_authors(self):
        citation = Citation()
        citation.raw[
            "ris"
        ] = "TI  - A title\nAU  - Alice\nAU  - Bob\nSP  - 10\nEP  - 12\nPY  - 2001\nER  -\nTI  - ignored"
        RIS().apply(citation)
        self.assertEqual(citation.title, "A title")
        self.assertEqual(citation.authors, ["Alice", "Bob"])
        self.assertEqual(citation.pages, "10-12")
        self.assertEqual(citation.year, 2001)

    def test_ignores_unknown_and_malformed_lines(self):
        citation = Citation()
        citation.raw["ris"] = "not a tag\nXX  - ignored\nTI  - Valid"
        RIS().apply(citation)
        self.assertEqual(citation.title, "Valid")

    def test_absent_ris_is_ignored(self):
        citation = Citation()
        self.assertIs(RIS().apply(citation), citation)

    def test_full_date_alphanumeric_range_and_duplicate_author(self):
        citation = Citation()
        citation.freezeOriginal()
        citation.authors = [["Jane", "Smith"]]
        citation.raw[
            "ris"
        ] = "AU  - Smith, Jane\nSP  - S15\nEP  - S21\nPY  - 2013/10/17/"
        RIS().apply(citation)
        self.assertEqual(citation.authors, [["Jane", "Smith"]])
        self.assertEqual(citation.pages, "S15-S21")
        self.assertEqual(citation.year, 2013)

    def test_chap_record_fills_missing_chapter_on_existing_book(self):
        for supplied, expected in (
            ("", "Book B"),
            ("|title=Editor book", "Editor book"),
        ):
            with self.subTest(supplied=supplied):
                citation = Parser.parse(
                    "{{Cite book|doi=10.1234/example" + supplied + "}}"
                )
                citation.freezeOriginal()
                citation.raw["ris"] = "TY  - CHAP\nTI  - Chapter A\nT2  - Book B\nER  -"
                RIS().apply(citation)
                self.assertEqual(
                    CiteTemplate(Mock()).format(citation),
                    "{{Cite book|title="
                    + expected
                    + "|chapter=Chapter A|doi=10.1234/example}}",
                )

    def test_chap_container_supersedes_only_html_fallback(self):
        for supplied, book, expected in (
            ("", None, "Book B"),
            ("|title=Editor", None, "Editor"),
            ("", "Citoid book", "Citoid book"),
            ("", "Chapter A", "Chapter A"),
        ):
            with self.subTest(supplied=supplied, book=book):
                citation = Parser.parse(
                    "{{Cite book|url=https://example.org/chapter" + supplied + "}}"
                )
                citation.freezeOriginal()
                citation.raw["soup"] = BeautifulSoup(
                    "<title>Chapter A</title>", "html.parser"
                )
                citation.raw["ris"] = "TY  - CHAP\nTI  - Chapter A\nT2  - Book B\nER  -"
                with patch("refill.dataparsers.citoid.session.get") as get:
                    get.return_value.status_code = 200 if book else 404
                    get.return_value.json.return_value = [
                        {
                            "itemType": "bookSection",
                            "bookTitle": book,
                            "title": "Chapter A",
                        }
                    ]
                    result = enrich_reference(
                        citation, [ParseURL(), Title(), Citoid(), RIS()]
                    )
                self.assertEqual(
                    CiteTemplate(Mock()).format(result),
                    "{{Cite book|url=https://example.org/chapter|title="
                    + expected
                    + "|chapter=Chapter A}}",
                )

    def test_ambiguous_ris_title_preserves_derived_book_title(self):
        for kind in ("book", "manuscript"):
            for tag in ("TI", "T1"):
                with self.subTest(kind=kind, tag=tag):
                    citation = Citation(type=kind)
                    citation.freezeOriginal()
                    citation.title = "Book B"
                    citation.raw["ris"] = tag + "  - Chapter A\nER  -"
                    RIS().apply(citation)
                    self.assertEqual(citation.title, "Book B")
                    self.assertFalse(citation.chapter)

    def test_chap_record_rejects_error_title_but_keeps_book(self):
        for tag in ("TI", "T1"):
            with self.subTest(tag=tag):
                citation = Citation(type="bookSection")
                citation.freezeOriginal()
                record = "TY  - CHAP\n{}  - 404 Not Found\nT2  - Book B\nER  -"
                citation.raw["ris"] = record.format(tag)
                RIS().apply(citation)
                self.assertEqual(citation.title, "Book B")
                self.assertFalse(citation.chapter)

    def test_ris_secondary_title_is_book_title(self):
        citation = Citation(type="bookSection")
        citation.freezeOriginal()
        citation.raw["ris"] = "TY  - CHAP\nTI  - Chapter\nT2  - Book\nER  -"
        RIS().apply(citation)
        self.assertEqual((citation.chapter, citation.title), ("Chapter", "Book"))
        self.assertNotIn("journal", citation)
