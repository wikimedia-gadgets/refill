import unittest

from refill.dataparsers import BadAuthors
from refill.models import Citation


class TestBadAuthors(unittest.TestCase):
    def test_bad_author_list_is_removed(self):
        citation = Citation()
        citation.freezeOriginal()
        citation.authors = ["Alice", "Bob 123"]
        citation.editors = ["Ed"]
        BadAuthors().apply(citation)
        self.assertEqual(citation.authors, ["Alice"])
        self.assertEqual(citation.editors, ["Ed"])

    def test_bad_editor_list_is_removed(self):
        citation = Citation()
        citation.freezeOriginal()
        citation.authors = ["Alice"]
        citation.editors = ["Smith: Jane"]
        BadAuthors().apply(citation)
        self.assertEqual(citation.authors, ["Alice"])
        self.assertEqual(citation.editors, [])

    def test_normal_names_are_preserved(self):
        citation = Citation(authors=["Alice Smith"], editors=["Bob Jones"])
        BadAuthors().apply(citation)
        self.assertEqual(citation.authors, ["Alice Smith"])
        self.assertEqual(citation.editors, ["Bob Jones"])
