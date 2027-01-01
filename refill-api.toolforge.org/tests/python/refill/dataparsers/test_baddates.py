import unittest
from datetime import date, timedelta

from refill.dataparsers import BadDates
from refill.models import Citation


class TestBadDates(unittest.TestCase):
    def test_original_date_is_preserved(self):
        for raw in ("9999", "9999-12", "9999-12-31"):
            with self.subTest(raw=raw):
                citation = Citation(date=raw)
                citation.freezeOriginal()
                before = citation.date
                BadDates().apply(citation)
                self.assertEqual(citation.date, before)

    def test_future_date_more_than_one_day_is_removed(self):
        citation = Citation()
        citation.freezeOriginal()
        citation.date = date.today() + timedelta(days=2)
        BadDates().apply(citation)
        self.assertNotIn("date", citation)

    def test_tomorrow_is_preserved(self):
        tomorrow = date.today() + timedelta(days=1)
        citation = Citation()
        citation.freezeOriginal()
        citation.date = tomorrow
        BadDates().apply(citation)
        self.assertEqual(citation.date, tomorrow)

    def test_missing_date_is_ignored(self):
        citation = Citation()
        self.assertIs(BadDates().apply(citation), citation)
