import unittest

from refill.dataparsers import RIS
from refill.models import Citation


class TestRIS(unittest.TestCase):
    def test_maps_fields_and_multiple_authors(self):
        citation = Citation()
        citation.raw["ris"] = (
            "TI  - A title\nAU  - Alice\nAU  - Bob\nSP  - 10\nEP  - 12\nPY  - 2001\nER  -\nTI  - ignored"
        )
        RIS().apply(citation)
        self.assertEqual(citation.title, "A title")
        self.assertEqual(citation.authors, ["Alice", "Bob"])
        self.assertEqual(citation.pages, "10-12")
        self.assertEqual(citation.year, 2001)

    def test_ignores_unknown_and_malformed_lines(self):
        citation = Citation()
        citation.raw["ris"] = "not a tag\nXX  - ignored\nTI  - Valid"
        RIS().apply(citation)
        self.assertEqual(citation.title, "Valid")

    def test_absent_ris_is_ignored(self):
        citation = Citation()
        self.assertIs(RIS().apply(citation), citation)

    def test_full_date_alphanumeric_range_and_duplicate_author(self):
        citation = Citation()
        citation.freezeOriginal()
        citation.authors = [["Jane", "Smith"]]
        citation.raw["ris"] = (
            "AU  - Smith, Jane\nSP  - S15\nEP  - S21\nPY  - 2013/10/17/"
        )
        RIS().apply(citation)
        self.assertEqual(citation.authors, [["Jane", "Smith"]])
        self.assertEqual(citation.pages, "S15-S21")
        self.assertEqual(citation.year, 2013)
