import unittest
from unittest.mock import patch

from refill.dataparsers import Citoid, Download, Title
from refill.dataparsers.enrichment import enrich_reference
from refill.models import Citation
from requests import RequestException


class TestEnrichment(unittest.TestCase):
    def test_failed_optional_parser_is_rolled_back_and_later_parsers_run(self):
        title, citoid = Title(), Citoid()

        def fail(citation):
            citation.title = "Discard this title"
            raise RequestException("provider unavailable")

        def add_website(citation):
            citation.website = "Later provider"

        citation = Citation(url="https://example.org", title="Earlier title")
        citation.freezeOriginal()
        with (
            patch.object(citoid, "apply", side_effect=fail),
            patch.object(title, "apply", side_effect=add_website),
        ):
            result = enrich_reference(citation, [citoid, title])

        self.assertEqual(result.title, "Earlier title")
        self.assertEqual(result.website, "Later provider")

    def test_optional_parser_errors_other_than_request_or_value_errors_propagate(self):
        citoid = Citoid()
        with patch.object(citoid, "apply", side_effect=TypeError("provider defect")):
            with self.assertRaises(TypeError):
                enrich_reference(Citation(url="https://example.org"), [citoid])

    def test_required_parser_errors_propagate(self):
        download = Download()
        with patch.object(download, "apply", side_effect=ValueError("fetch failed")):
            with self.assertRaises(ValueError):
                enrich_reference(Citation(url="https://example.org"), [download])
