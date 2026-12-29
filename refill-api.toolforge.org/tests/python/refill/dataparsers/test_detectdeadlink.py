import unittest
from types import SimpleNamespace

from refill.dataparsers import DetectDeadLink
from refill.utils import HomepageRedirectError

from ._helpers import parsed_citation


class TestDetectDeadLink(unittest.TestCase):
    def test_long_path_redirect_to_homepage_raises(self):
        citation = parsed_citation("https://example.org/a/b/c/d")
        citation.raw["downloaded"] = SimpleNamespace(url="https://example.org/")
        with self.assertRaises(HomepageRedirectError):
            DetectDeadLink().apply(citation)

    def test_long_path_redirect_to_another_article_is_allowed(self):
        citation = parsed_citation("https://example.org/a/b/c/d")
        citation.raw["downloaded"] = SimpleNamespace(url="https://example.org/a/b/")
        self.assertIs(DetectDeadLink().apply(citation), citation)

    def test_missing_download_is_ignored(self):
        citation = parsed_citation("https://example.org/a/b/c/d")
        self.assertIs(DetectDeadLink().apply(citation), citation)

    def test_short_article_redirect_to_root_raises(self):
        citation = parsed_citation("https://example.org/article")
        citation.raw["downloaded"] = SimpleNamespace(url="https://example.org/")
        with self.assertRaises(HomepageRedirectError):
            DetectDeadLink().apply(citation)

    def test_deep_article_redirect_to_shallow_article_is_allowed(self):
        citation = parsed_citation("https://example.org/a/b/c/d")
        citation.raw["downloaded"] = SimpleNamespace(url="https://example.org/article")
        self.assertIs(DetectDeadLink().apply(citation), citation)
