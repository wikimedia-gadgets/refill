import unittest
from unittest.mock import Mock

from bs4 import BeautifulSoup
from refill.formatters import CiteTemplate
from refill.models import Citation
from refill.utils.errors import UnknownArchiveStatusError


class TestArchiveStatus(unittest.TestCase):
    def setUp(self):
        ctx = Mock()
        ctx.getPage.return_value = False
        ctx.getDateFormat.return_value = False
        self.formatter = CiteTemplate(ctx)
        self.url = "https://example.org/article"
        self.citation = Citation(url=self.url, archiveurl="https://archive.org/a")
        self.citation.freezeOriginal()

    def test_observed_status(self):
        for code, status in ((200, "live"), (404, "dead"), (410, "dead")):
            with self.subTest(code=code):
                self.citation.raw["url_status_observation"] = (self.url, self.url, code)
                self.citation.raw["soup"] = BeautifulSoup(
                    "<title>Article</title>", "html.parser"
                )
                self.assertIn(
                    f"|url-status={status}", self.formatter.format(self.citation)
                )

    def test_unknown_or_unrelated_observation_does_not_rewrite(self):
        for observation in (
            None,
            (self.url, self.url, 503),
            (self.url, "https://example.org/", 200),
            ("https://archive.org/a", "https://archive.org/a", 200),
        ):
            with self.subTest(observation=observation):
                self.citation.raw.clear()
                if observation is not None:
                    self.citation.raw["url_status_observation"] = observation
                with self.assertRaises(UnknownArchiveStatusError):
                    self.formatter.format(self.citation)

    def test_explicit_live_status(self):
        citation = Citation(
            url=self.url, archiveurl="https://archive.org/a", deadurl=False
        )
        self.assertIn("|url-status=live", self.formatter.format(citation))

    def test_soft_error_or_missing_title_is_unknown(self):
        self.citation.raw["url_status_observation"] = (self.url, self.url, 200)
        for html in (
            "<title>404 Page not found</title>",
            "<title>404 Page Not Found | Example News</title>",
            "<title>Example News – Page Not Found</title>",
            "<title>Example News — 404 Not Found</title>",
            "<title>Access Denied | Example News</title>",
            "<title>Sign in</title>",
            "<title>Page unavailable</title>",
            "<title>Website for sale</title>",
            "<title>Authentication required - Publisher</title>",
            "<title>Log in to Publisher</title>",
            "",
        ):
            with self.subTest(html=html):
                self.citation.raw["soup"] = BeautifulSoup(html, "html.parser")
                with self.assertRaises(UnknownArchiveStatusError):
                    self.formatter.format(self.citation)

    def test_root_url_normalization(self):
        from refill.utils.urlstatus import same_url

        self.assertTrue(same_url("https://EXAMPLE.org", "https://example.org:443/"))
        self.assertFalse(same_url("https://example.org/a", "https://example.org/a/"))
        self.assertFalse(same_url("https://example.org:0/a", "https://example.org/a"))
        self.assertTrue(
            same_url(
                "https://example.org/café?q=café",
                "https://example.org/caf%C3%A9?q=caf%C3%A9",
            )
        )
        self.assertFalse(
            same_url("https://example.org/a%2Fb", "https://example.org/a/b")
        )

    def test_legitimate_subject_words_do_not_make_page_unknown(self):
        self.citation.raw["url_status_observation"] = (self.url, self.url, 200)
        for title in (
            "Article on error correction",
            "Authentication protocols in distributed systems",
            "Login security for research portals",
            "Example News | How to fix a 404 Page Not Found error",
            "404 occurrences of a rare species",
        ):
            with self.subTest(title=title):
                self.citation.raw["soup"] = BeautifulSoup(
                    f"<title>{title}</title>", "html.parser"
                )
                self.assertIn("|url-status=live", self.formatter.format(self.citation))
