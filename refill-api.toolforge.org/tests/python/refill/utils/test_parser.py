import unittest
from datetime import date

from refill.utils import Parser


class TestParser(unittest.TestCase):
    def test_known_template_and_identifiers(self):
        citation = Parser.parse("{{Cite journal|title=Paper|doi=10.1/test|pmid=123}}")
        self.assertEqual(citation.type, "journalArticle")
        self.assertEqual(citation.title, "Paper")
        self.assertEqual(citation.doi, "10.1/test")
        self.assertEqual(citation.pmid, "123")

    def test_unknown_parameter_rejects_reference(self):
        self.assertFalse(
            Parser.parse("{{Cite web|url=https://example.org|unknown=keep me}}")
        )

    def test_unparseable_text_and_unlocatable_title_are_rejected(self):
        self.assertFalse(Parser.parse("text [https://example.org title]"))
        self.assertFalse(Parser.parse("{{Cite web|title=No locator}}"))

    def test_unsupported_or_conflicting_status_is_not_rewritten(self):
        for status in (
            "url-status=unfit",
            "url-status=live|deadurl=y",
            "url-status=live",
        ):
            with self.subTest(status=status):
                self.assertFalse(
                    Parser.parse("{{Cite web|url=https://example.org|" + status + "}}")
                )

    def test_webarchive_fields_are_preserved(self):
        citation = Parser.parse(
            "[https://example.org]{{webarchive|url=https://archive.org/a|date=1 January 2000}}"
        )
        self.assertEqual(citation.archiveurl, "https://archive.org/a")
        self.assertEqual(citation.archivedate, date(2000, 1, 1))

    def test_rejects_annotations_and_multiple_sources(self):
        for text in (
            "[https://example.org/a One] {{Subscription required}}",
            "[https://example.org/a One] https://example.org/b",
            "{{Cite web|url=https://example.org/a}} {{Cite journal|doi=10.1234/test}}",
        ):
            with self.subTest(text=text):
                self.assertFalse(Parser.parse(text))
