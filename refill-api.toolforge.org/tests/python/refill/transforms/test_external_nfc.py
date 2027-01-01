from unittest.mock import Mock, patch

from refill.transforms import FillExternal

from ._helpers import ContextTestCase


class TestExternalNFC(ContextTestCase):
    def test_generated_caption_is_nfc_but_target_is_not_rewritten(self):
        target = "https://example.org/e\u0301"
        parser = Mock()
        parser.apply.side_effect = lambda citation: setattr(
            citation, "title", "Cafe\u0301"
        )
        with patch("refill.transforms.fillexternal.DefaultChain", [parser]):
            self.apply(FillExternal(self.context), target)
        self.assertEqual(self.context.getResult()["wikicode"], f"[{target} Café]")
