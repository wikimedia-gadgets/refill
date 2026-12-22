import unittest

from refill.utils.accessurl import same_download_url


class TestAccessURL(unittest.TestCase):
    def test_conservative_url_identity(self):
        for left, right in (
            ("https://EXAMPLE.org:443", "https://example.org/"),
            ("https://example.org/café", "https://example.org/caf%C3%A9"),
        ):
            self.assertTrue(same_download_url(left, right))
        for left, right in (
            ("https://example.org/a", "https://example.org/a/"),
            ("http://example.org/a", "https://example.org/a"),
            ("https://example.org/a?x=1", "https://example.org/a?x=2"),
            ("https://example.org:0/a", "https://example.org/a"),
            ("not a URL", "not a URL"),
        ):
            self.assertFalse(same_download_url(left, right))
