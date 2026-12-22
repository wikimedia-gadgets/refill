import unittest
from datetime import date, timedelta

from bs4 import BeautifulSoup
from refill.dataparsers import RIS, BadAuthors, BadDates, DefaultChain, ParseSpecial
from refill.models import Citation

from ._helpers import parsed_citation


class TestFinalValidationOrder(unittest.TestCase):
    def test_ris_names_and_special_dates_are_validated(self):
        citation = parsed_citation("https://genome.ch.bbc.co.uk/programme")
        citation.freezeOriginal()
        citation.doi = "10.1/test"
        citation.raw[
            "ris"
        ] = "DO  - 10.1/test\nTI  - Program\nAU  - Bad|Name\nAU  - Good Name"
        future = (date.today() + timedelta(days=10)).isoformat()
        citation.raw["soup"] = BeautifulSoup(
            f'<a href="/schedules/x">Monday, {future}'
            '<span class="time">12:00</span></a>',
            "html.parser",
        )
        order = [type(parser) for parser in DefaultChain]
        self.assertLess(order.index(BadAuthors), order.index(RIS))
        self.assertGreater(
            len(order) - 1 - order[::-1].index(BadAuthors), order.index(RIS)
        )
        self.assertGreater(
            len(order) - 1 - order[::-1].index(BadDates), order.index(ParseSpecial)
        )
        ParseSpecial().apply(citation)
        self.assertIn("date", citation)
        del citation.date
        for parser in DefaultChain:
            if isinstance(parser, (RIS, BadAuthors, BadDates, ParseSpecial)):
                parser.apply(citation)
        self.assertEqual(citation.authors, ["Good Name"])
        self.assertNotIn("date", citation)

    def test_original_date_is_not_removed(self):
        citation = Citation(date=date.today() + timedelta(days=10))
        citation.freezeOriginal()
        BadDates().apply(citation)
        self.assertIn("date", citation)
