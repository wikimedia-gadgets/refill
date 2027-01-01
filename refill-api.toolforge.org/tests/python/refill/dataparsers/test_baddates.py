import unittest
from datetime import date, timedelta

from refill.dataparsers import BadDates
from refill.models import Citation


class TestBadDates(unittest.TestCase):
    def test_future_date_more_than_one_day_is_removed(self):
        citation = Citation()
        citation.freezeOriginal()
        citation.date = date.today() + timedelta(days=2)
        BadDates().apply(citation)
        self.assertNotIn("date", citation)

    def test_tomorrow_is_preserved(self):
        tomorrow = date.today() + timedelta(days=1)
        citation = Citation(date=tomorrow)
        BadDates().apply(citation)
        self.assertEqual(citation.date, tomorrow)

    def test_missing_date_is_ignored(self):
        citation = Citation()
        self.assertIs(BadDates().apply(citation), citation)

    def test_future_and_negative_derived_years_removed(self):
        for value in (9999, -1):
            with self.subTest(value=value):
                citation = Citation()
                citation.freezeOriginal()
                citation.year = value
                BadDates().apply(citation)
                self.assertNotIn("year", citation)

    def test_date_takes_precedence_over_derived_year(self):
        citation = Citation(date=date(2020, 1, 1))
        citation.freezeOriginal()
        citation.year = 2021
        BadDates().apply(citation)
        self.assertNotIn("year", citation)
        self.assertEqual(citation.date, date(2020, 1, 1))

    def test_original_year_takes_precedence_over_derived_date(self):
        citation = Citation(year=2020)
        citation.freezeOriginal()
        citation.date = date(2021, 1, 1)
        BadDates().apply(citation)
        self.assertEqual(citation.year, 2020)
        self.assertNotIn("date", citation)

    def test_explicit_year_is_not_removed(self):
        citation = Citation(year=9999)
        citation.freezeOriginal()
        BadDates().apply(citation)
        self.assertEqual(citation.year, 9999)
