import unittest

from refill.dataparsers import ParseURL
from refill.models import Citation

from ._helpers import parsed_citation


class TestParseURL(unittest.TestCase):
    def test_parses_url(self):
        citation = parsed_citation("https://example.org/a?q=1")
        self.assertEqual(citation.raw["parsedUrl"].netloc, "example.org")
        self.assertEqual(citation.raw["parsedUrl"].args["q"], "1")

    def test_missing_url_is_unchanged(self):
        citation = Citation()
        self.assertIs(ParseURL().apply(citation), citation)
        self.assertNotIn("parsedUrl", citation.raw)
