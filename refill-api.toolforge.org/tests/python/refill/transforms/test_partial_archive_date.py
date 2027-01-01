from unittest.mock import patch

from refill.transforms import FillRef

from ._helpers import ContextTestCase


class TestPartialArchiveDate(ContextTestCase):
    def test_incomplete_archive_date_does_not_abort_other_references(self):
        bad = (
            "[https://example.org/a A] "
            "{{Webarchive|url=https://web.archive.org/a|date=2020}}"
        )
        with patch("refill.transforms.fillref.DefaultChain", []):
            self.apply(
                FillRef(self.context),
                f"<ref>{bad}</ref><ref>[https://example.org/b B]</ref>",
            )
        result = self.context.getResult()
        self.assertIn(f"<ref>{bad}</ref>", result["wikicode"])
        self.assertIn(
            "{{Cite web|url=https://example.org/b|title=B}}", result["wikicode"]
        )
        self.assertEqual(result["errors"][0]["type"], "MissingArchiveDateError")
