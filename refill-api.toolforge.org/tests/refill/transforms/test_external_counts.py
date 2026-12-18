from unittest.mock import Mock, patch

from refill.transforms import FillExternal

from ._helpers import ContextTestCase


class TestExternalCounts(ContextTestCase):
    def test_only_successfully_filled_links_are_counted(self):
        def fill(citation):
            if citation.url.endswith("/ok"):
                citation.title = "Title"

        parser = Mock()
        parser.apply.side_effect = fill
        with patch("refill.transforms.fillexternal.DefaultChain", [parser]):
            self.apply(
                FillExternal(self.context),
                "https://example.org/ok https://example.org/no",
            )
        metadata = self.context.getResult()["transforms"]["FillExternal"]
        self.assertEqual(metadata["metadata"]["count"], 1)
        self.assertEqual(metadata["percentage"], 1)

    def test_no_bare_links_reports_zero(self):
        self.apply(FillExternal(self.context), "[https://example.org Already titled]")
        metadata = self.context.getResult()["transforms"]["FillExternal"]
        self.assertEqual(metadata["metadata"]["count"], 0)
