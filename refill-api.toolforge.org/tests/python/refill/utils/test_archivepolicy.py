import unittest

import mwparserfromhell
from refill.utils.archivepolicy import (
    is_deprecated_archive,
    reference_has_deprecated_archive,
)


class TestArchivePolicy(unittest.TestCase):
    def test_hostname_matching(self):
        for url in (
            "https://archive.is:443/a",
            "https://WWW.ARCHIVE.TODAY./a",
            "//archive.vn/a",
            "https://example.org@archive.ph/a",
        ):
            with self.subTest(url=url):
                self.assertTrue(is_deprecated_archive(url))

        for url in (
            "",
            "https://[invalid",
            "https://archive.is@example.org/a",
            "https://archive.is.example.org/a",
            "https://web.archive.org/",
        ):
            with self.subTest(url=url):
                self.assertFalse(is_deprecated_archive(url))

    def test_reference_scan_recognizes_url_parameters_in_markup(self):
        for source in (
            "{{Cite web|url=//archive.today/abc|title=Title}}",
            "{{Cite web|archive-url=//archive.today/abc|title=Title}}",
        ):
            with self.subTest(source=source):
                self.assertTrue(
                    reference_has_deprecated_archive(mwparserfromhell.parse(source))
                )
