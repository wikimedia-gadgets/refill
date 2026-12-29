import unittest
from unittest.mock import patch

from refill.dataparsers import ArchiveIs, DefaultChain
from refill.models import Citation
from refill.utils.archivepolicy import ARCHIVE_TODAY_DOMAINS, DeprecatedArchiveError


class TestArchiveIs(unittest.TestCase):
    def test_all_known_domains_are_rejected_before_download(self):
        for domain in ARCHIVE_TODAY_DOMAINS:
            for url in (
                "https://{}/short".format(domain),
                "http://WWW.{}./20200102030405/https://example.org".format(
                    domain.upper()
                ),
            ):
                with self.subTest(url=url), patch("refill.utils.session.get") as get:
                    citation = Citation(url=url)
                    with self.assertRaises(DeprecatedArchiveError):
                        for parser in DefaultChain:
                            parser.apply(citation)
                    get.assert_not_called()
                    self.assertEqual(citation.url, url)
                    self.assertFalse(citation.archiveurl)

    def test_existing_archive_field_is_rejected(self):
        citation = Citation(
            url="https://example.org/a", archiveurl="https://archive.ph/abc"
        )
        with self.assertRaises(DeprecatedArchiveError):
            ArchiveIs().apply(citation)
        self.assertEqual(citation.url, "https://example.org/a")
        self.assertEqual(citation.archiveurl, "https://archive.ph/abc")

    def test_unrelated_hosts_and_other_archives_are_not_rejected(self):
        for url in (
            "https://archive.is.example.org/a",
            "https://notarchive.is/a",
            "https://example.org/archive.is",
            "https://example.org/?url=https://archive.is/a",
            "https://archive.is@example.org/a",
            "https://web.archive.org/web/20200101/https://example.org",
        ):
            with self.subTest(url=url):
                citation = Citation(url=url)
                self.assertIs(ArchiveIs().apply(citation), citation)

    def test_provider_supplied_archive_is_rejected_at_end_of_chain(self):
        citation = Citation(url="https://example.org/a")
        citation.archiveurl = "https://archive.is/abc"
        self.assertIsInstance(DefaultChain[-1], ArchiveIs)
        with self.assertRaises(DeprecatedArchiveError):
            DefaultChain[-1].apply(citation)
