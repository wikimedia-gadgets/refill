import unittest
from types import SimpleNamespace
from unittest.mock import patch

from refill.dataparsers import NCBI
from refill.models import Citation


class TestNCBI(unittest.TestCase):
    @patch("refill.dataparsers.ncbi.session.get")
    def test_original_pmid_takes_precedence(self, get):
        get.return_value = SimpleNamespace(
            status_code=200, headers={}, content=b"RIS data"
        )
        citation = Citation(pmid="123", pmc="PMC456")
        NCBI().apply(citation)
        get.assert_called_once_with(
            NCBI.ENDPOINT + "/pmid",
            params={"format": "ris", "id": "123", "download": "true"},
        )
        self.assertEqual(citation.raw["ris"], "RIS data")

    @patch("refill.dataparsers.ncbi.session.get")
    def test_original_pmc_is_requested(self, get):
        get.return_value = SimpleNamespace(status_code=200, headers={}, content=b"RIS")
        citation = Citation(pmc="PMC456")
        NCBI().apply(citation)
        self.assertEqual(get.call_args[0][0], NCBI.ENDPOINT + "/pmc")
        self.assertEqual(get.call_args[1]["params"]["id"], "PMC456")

    @patch("refill.dataparsers.ncbi.session.get")
    def test_derived_identifiers_are_not_requested(self, get):
        citation = Citation()
        citation.freezeOriginal()
        citation.pmid = "123"
        NCBI().apply(citation)
        get.assert_not_called()

    @patch("refill.dataparsers.ncbi.session.get")
    def test_failed_response_does_not_store_ris(self, get):
        get.return_value.status_code = 500
        citation = Citation(pmid="123")
        NCBI().apply(citation)
        self.assertNotIn("ris", citation.raw)
