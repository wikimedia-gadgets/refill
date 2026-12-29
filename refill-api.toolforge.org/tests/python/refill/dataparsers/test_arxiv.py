import unittest

from refill.dataparsers import ArXiv

from ._helpers import parsed_citation


class TestArxiv(unittest.TestCase):
    def test_extracts_abstract_identifier_and_clears_arxiv_journal(self):
        citation = parsed_citation("https://arxiv.org/abs/1234.5678")
        citation.freezeOriginal()
        citation.journal = "arXiv preprint"
        ArXiv().apply(citation)
        self.assertEqual(citation.arxiv, "1234.5678")
        self.assertNotIn("journal", citation)

    def test_other_paths_are_ignored(self):
        citation = parsed_citation("https://arxiv.org/pdf/1234.5678")
        ArXiv().apply(citation)
        self.assertNotIn("arxiv", citation)

    def test_other_domains_are_ignored(self):
        citation = parsed_citation("https://example.org/abs/1234.5678")
        ArXiv().apply(citation)
        self.assertNotIn("arxiv", citation)

    def test_preserves_legacy_category(self):
        citation = parsed_citation("https://arxiv.org/abs/hep-th/9901001")
        self.assertEqual(ArXiv().apply(citation).arxiv, "hep-th/9901001")
