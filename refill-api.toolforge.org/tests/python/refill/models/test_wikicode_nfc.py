import unittest

from refill.models import Context


class TestWikicodeNFC(unittest.TestCase):
    def setUp(self):
        self.context = Context()
        self.addCleanup(self.context.executor.shutdown)

    def test_non_nfc_wikitext_is_preserved_for_browser_review(self):
        source = "https://example.org/e\u0301"
        self.context.applyTransforms(source)
        result = self.context.getResult()
        self.assertEqual(result["origWikicode"], source)
        self.assertEqual(result["wikicode"], source)
        self.assertEqual(result["markedWikicode"], source)

    def test_nfc_and_percent_encoded_url_are_safe(self):
        for source in ("Café 東京 👩‍🔬", "https://example.org/e%CC%81"):
            with self.subTest(source=source):
                self.context.applyTransforms(source)
                self.assertEqual(self.context.getResult()["wikicode"], source)
