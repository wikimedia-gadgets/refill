import unittest
from unicodedata import is_normalized
from unittest.mock import Mock

from refill.formatters import CiteTemplate
from refill.models import Citation
from refill.utils.wikinormalization import normalize_display_text


class TestWikiNFC(unittest.TestCase):
    def test_human_metadata_normalized_only_at_output(self):
        context = Mock()
        context.getPage.return_value = False
        context.getDateFormat.return_value = False
        citation = Citation(title="Cafe\u0301", authors=[["Jose\u0301", "Mun\u0303oz"]])
        text = CiteTemplate(context).format(citation)
        self.assertIn("|title=Café|first=José|last=Muñoz", text)
        self.assertTrue(is_normalized("NFC", text))
        self.assertEqual(citation.title, "Cafe\u0301")

    def test_opaque_identifiers_are_not_normalized(self):
        context = Mock()
        context.getPage.return_value = False
        context.getDateFormat.return_value = False
        citation = Citation(
            url="https://example.org/e\u0301", doi="10.1/e\u0301", title="Cafe\u0301"
        )
        text = CiteTemplate(context).format(citation)
        self.assertIn("|url=https://example.org/e\u0301", text)
        self.assertIn("|doi=10.1/e\u0301", text)
        self.assertIn("|title=Café", text)
        self.assertFalse(is_normalized("NFC", text))

    def test_embedded_markup_and_locators_are_preserved(self):
        for value in (
            "[[Cafe\u0301]]",
            "https://example.org/e\u0301",
            "{{Cafe\u0301}}",
            "10.1/e\u0301",
        ):
            self.assertEqual(normalize_display_text(value), value)
        self.assertEqual(normalize_display_text("Cafe\u0301 東京 👩‍🔬"), "Café 東京 👩‍🔬")

    def test_long_words_and_embedded_email_addresses(self):
        word = "a" * 16000
        for suffix in ("", "@localhost", " @example.org"):
            with self.subTest(suffix=suffix):
                self.assertEqual(
                    normalize_display_text("Cafe\u0301 " + word + suffix),
                    "Café " + word + suffix,
                )
        address = "Contact: Jose\u0301@example.org"
        self.assertEqual(normalize_display_text(address), address)

    def test_ordinary_title_punctuation_does_not_discard_normalization(self):
        self.assertEqual(
            normalize_display_text("Report: Cafe\u0301 / 2026 @ Home"),
            "Report: Café / 2026 @ Home",
        )
