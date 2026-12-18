import unittest
from unittest.mock import Mock, patch

from refill.dataparsers import Citoid

from ._helpers import parsed_citation


class TestCitoidBadData(unittest.TestCase):
    def setUp(self):
        patcher = patch("refill.dataparsers.citoid.session.get")
        self.get = patcher.start()
        self.addCleanup(patcher.stop)

    def apply_metadata(self, citation, **metadata):
        self.get.return_value = Mock(status_code=200)
        self.get.return_value.json.return_value = [{"itemType": "webpage", **metadata}]
        return Citoid().apply(citation)

    def test_rejects_known_bad_titles(self):
        # Independent examples also catch accidentally removed blocklist entries.
        for title in (
            "Central Authentication Service",
            "domain is for sale",
            "500 Internal Server Error",
            "Redirect Notice",
            "Privacy Settings",
            "SSRN Temporarily Unavailable",
            "SEITE NICHT GEFUNDEN",
            "PÁGINA NO ENCONTRADA",
            "страница не найдена",
            "الصفحة غير موجودة",
            "找不到网页",
            "お探しのページは見つかりませんでした",
            "\t\n SIGN IN \u00a0",
            "ſign in",  # Unicode casefold, not just lower().
        ):
            with self.subTest(title=title):
                citation = parsed_citation("https://example.org/article")
                self.assertIs(
                    self.apply_metadata(citation, title=title, publisher="Press"),
                    citation,
                )
                self.assertEqual(citation.title, "")
                self.assertEqual(citation.publisher, "Press")

    def test_rejects_every_blocklisted_title_in_normalized_forms(self):
        for entry in Citoid.BADDATA:
            for title in (entry, " \t" + entry.upper() + "\n "):
                with self.subTest(title=title):
                    citation = parsed_citation("https://example.org/article")
                    self.apply_metadata(citation, title=title, publisher="Press")
                    self.assertEqual(citation.title, "")
                    self.assertEqual(citation.publisher, "Press")

    def test_accepts_titles_containing_blocklisted_words(self):
        for title in (
            "Log In: A History of Authentication",
            "A Study of Error 404",
            "Understanding Privacy Settings",
            "An Unknown Species",
            "The 404",
            "Sign In!",
            "Log  In",  # Internal whitespace is not normalized.
            "Página no encontrada: un estudio",
        ):
            with self.subTest(title=title):
                citation = parsed_citation("https://example.org/article")
                self.apply_metadata(citation, title="  " + title + "  ")
                self.assertEqual(citation.title, title)

    def test_rejected_title_preserves_derived_title(self):
        citation = parsed_citation("https://example.org/article")
        citation.freezeOriginal()
        citation.title = "Title from another parser"
        self.assertFalse(citation.isOriginal("title"))

        self.apply_metadata(citation, title="SIGN IN", publisher="Press")

        self.assertEqual(citation.title, "Title from another parser")
        self.assertEqual(citation.publisher, "Press")

    def test_valid_title_can_replace_derived_title(self):
        citation = parsed_citation("https://example.org/article")
        citation.freezeOriginal()
        citation.title = "Earlier derived title"

        self.apply_metadata(citation, title="A better article title")

        self.assertEqual(citation.title, "A better article title")

    def test_rejected_title_preserves_editor_title(self):
        citation = parsed_citation("https://example.org/article")
        citation.title = "Editor-supplied title"
        citation.freezeOriginal()
        self.assertTrue(citation.isOriginal("title"))

        self.apply_metadata(citation, title="Domain for Sale", publisher="Press")

        self.assertEqual(citation.title, "Editor-supplied title")
        self.assertEqual(citation.publisher, "Press")

    def test_blocklist_only_filters_title_fields(self):
        citation = parsed_citation("https://example.org/article")
        self.apply_metadata(
            citation,
            itemType="journalArticle",
            title="Log In",
            publisher="Report",
            publicationTitle="Unknown",
            websiteTitle="ScienceDirect",
            author=["Missing"],
        )

        self.assertEqual(citation.title, "")
        self.assertEqual(citation.type, "journalArticle")
        self.assertEqual(citation.publisher, "Report")
        self.assertEqual(citation.journal, "Unknown")
        self.assertEqual(citation.website, "ScienceDirect")
        self.assertEqual(citation.authors, ["Missing"])

    def test_book_section_title_mapping(self):
        for metadata, expected_type, expected_title, expected_chapter in (
            ({"bookTitle": "Log In"}, "webpage", "", ""),
            (
                {"title": "Valid chapter", "bookTitle": "  SIGN IN  "},
                "webpage",
                "Valid chapter",
                "",
            ),
            (
                {"title": "Log In", "bookTitle": "Valid book"},
                "bookSection",
                "Valid book",
                "",
            ),
            ({"title": "Log In", "bookTitle": "Sign In"}, "webpage", "", ""),
            (
                {"title": "Valid chapter", "bookTitle": "Valid book"},
                "bookSection",
                "Valid book",
                "Valid chapter",
            ),
            ({"bookTitle": "Valid book"}, "bookSection", "Valid book", ""),
        ):
            with self.subTest(metadata=metadata):
                citation = parsed_citation("https://example.org/article")
                citation.freezeOriginal()
                self.apply_metadata(
                    citation, itemType="bookSection", publisher="Press", **metadata
                )
                self.assertEqual(citation.type, expected_type)
                self.assertEqual(citation.title, expected_title)
                self.assertEqual(citation.chapter, expected_chapter)
                self.assertEqual(citation.publisher, "Press")
