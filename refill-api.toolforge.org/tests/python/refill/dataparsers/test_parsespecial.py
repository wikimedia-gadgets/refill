import unittest
from datetime import date

from bs4 import BeautifulSoup
from refill.dataparsers import ParseSpecial

from ._helpers import parsed_citation


class TestParseSpecial(unittest.TestCase):
    def test_bbc_genome_extracts_date_and_broadcast_type(self):
        citation = parsed_citation("https://genome.ch.bbc.co.uk/programme")
        citation.raw["soup"] = BeautifulSoup(
            '<a href="/schedules/x">Monday, 1 January 2000<span class="time">12:00</span></a>'
            '<aside class="block">radio<img src="x"></aside>',
            "html.parser",
        )
        ParseSpecial().apply(citation)
        self.assertEqual(citation.date, date(2000, 1, 1))
        self.assertEqual(citation.type, "radioBroadcast")

    def test_unmatched_domain_does_not_extract(self):
        citation = parsed_citation("https://example.org/")
        citation.raw["soup"] = BeautifulSoup(
            '<aside class="block">radio<img></aside>', "html.parser"
        )
        ParseSpecial().apply(citation)
        self.assertEqual(citation.type, "webpage")

    def test_matchers_support_lists_and_callables(self):
        citation = parsed_citation("https://example.org/")
        parser = ParseSpecial()
        self.assertTrue(parser._matchCitation(citation, ["example.org", "other.org"]))
        self.assertTrue(
            parser._matchCitation(citation, lambda item: item.url.startswith("https:"))
        )
        with self.assertRaises(ValueError):
            parser._matchCitation(citation, 42)
