import unittest

from refill.formatters import Plainlink
from refill.models import Citation


class TestPlainlink(unittest.TestCase):
    def test_formats_url_and_title(self):
        self.assertEqual(
            Plainlink().format(Citation(url="https://example.org", title="Example")),
            "[https://example.org Example]",
        )

    def test_preserves_empty_title(self):
        self.assertEqual(
            Plainlink().format(Citation(url="https://example.org")),
            "[https://example.org ]",
        )
