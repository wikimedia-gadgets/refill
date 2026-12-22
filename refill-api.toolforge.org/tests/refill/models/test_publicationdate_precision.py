import unittest
from datetime import date
from unittest.mock import Mock

from refill.dataparsers import BadDates
from refill.formatters import CiteTemplate
from refill.models import Citation


class TestPublicationDatePrecision(unittest.TestCase):
    def test_partial_and_complete_publication_dates(self):
        ctx = Mock()
        ctx.getPage.return_value = False
        ctx.getDateFormat.return_value = "dmy"
        formatter = CiteTemplate(ctx)
        for raw, stored, rendered in (
            ("2020", "2020", "2020"),
            ("March 2020", "2020-03", "March 2020"),
            ("2020-03", "2020-03", "March 2020"),
            ("mars 2020", "2020-03", "March 2020"),
            ("marzo de 2020", "2020-03", "March 2020"),
            ("2020-03-15", date(2020, 3, 15), "15 March 2020"),
        ):
            with self.subTest(raw=raw):
                citation = Citation(date=raw)
                self.assertEqual(citation.date, stored)
                self.assertIn(f"|date={rendered}}}}}", formatter.format(citation))

    def test_capture_and_access_dates_require_a_day(self):
        for field in ("archivedate", "accessdate"):
            for raw in ("2020", "2020-03", "March 2020", "mars 2020", "yesterday"):
                with self.subTest(field=field, raw=raw):
                    with self.assertRaises(ValueError):
                        Citation(**{field: raw})

    def test_partial_dates_are_validated(self):
        for raw in ("2020-13", "0000", "yesterday"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                Citation(date=raw)
        citation = Citation()
        citation.freezeOriginal()
        citation.date = "9999-12"
        BadDates().apply(citation)
        self.assertNotIn("date", citation)
