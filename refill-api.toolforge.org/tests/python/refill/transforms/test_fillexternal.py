from unittest.mock import Mock, patch

from refill.transforms import FillExternal

from ._helpers import ContextTestCase


class TestFillExternal(ContextTestCase):
    def test_adds_title_to_bare_external_link(self):
        transform = FillExternal(self.context)
        parser = Mock()
        parser.apply.side_effect = lambda citation: setattr(
            citation, "title", "Example"
        )
        with patch("refill.transforms.fillexternal.DefaultChain", [parser]):
            result = self.apply(transform, "See https://example.org")
        self.assertEqual(result, "See [https://example.org Example]")
        self.assertEqual(
            self.context.transformMetadata["FillExternal"]["state"], "FETCHING"
        )

    def test_existing_link_title_is_preserved(self):
        transform = FillExternal(self.context)
        parser = Mock()
        with patch("refill.transforms.fillexternal.DefaultChain", [parser]):
            result = self.apply(transform, "See [https://example.org Existing]")
        self.assertEqual(result, "See [https://example.org Existing]")
        parser.apply.assert_not_called()

    def test_parser_exception_does_not_cancel_other_links(self):
        def enrich(citation):
            if citation.url.endswith("/bad"):
                raise ValueError("download failed")
            citation.title = "Other link"

        parser = Mock()
        parser.apply.side_effect = enrich
        with patch("refill.transforms.fillexternal.DefaultChain", [parser]):
            result = self.apply(
                FillExternal(self.context),
                "https://example.org/bad and https://example.org/good",
            )
        self.assertEqual(
            result, "https://example.org/bad and [https://example.org/good Other link]"
        )
        self.assertEqual(self.context.errors[0]["type"], "ValueError")

    def test_missing_title_keeps_original_link(self):
        with patch("refill.transforms.fillexternal.DefaultChain", []):
            self.assertEqual(
                self.apply(FillExternal(self.context), "https://example.org"),
                "https://example.org",
            )
