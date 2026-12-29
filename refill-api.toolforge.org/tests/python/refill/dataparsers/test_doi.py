import unittest
from types import SimpleNamespace
from unittest.mock import patch

from refill.dataparsers import DOI
from refill.models import Citation


class TestDOI(unittest.TestCase):
    @patch("refill.dataparsers.doi.session.get")
    def test_original_doi_fetches_ris(self, get):
        get.return_value = SimpleNamespace(
            status_code=200, headers={}, content=b"TY  - JOUR"
        )
        citation = Citation(doi="10.1/test")
        DOI().apply(citation)
        get.assert_called_once_with(
            "https://doi.org/10.1/test",
            headers={"Accept": "application/x-research-info-systems"},
        )
        self.assertEqual(citation.raw["ris"], "TY  - JOUR")

    @patch("refill.dataparsers.doi.session.get")
    def test_derived_doi_is_not_fetched(self, get):
        citation = Citation()
        citation.freezeOriginal()
        citation.doi = "10.1/test"
        DOI().apply(citation)
        get.assert_not_called()

    @patch("refill.dataparsers.doi.session.get")
    def test_failure_does_not_store_ris(self, get):
        get.return_value.status_code = 404
        citation = Citation(doi="10.1/test")
        DOI().apply(citation)
        self.assertNotIn("ris", citation.raw)
