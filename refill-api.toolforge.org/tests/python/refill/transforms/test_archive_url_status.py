from unittest.mock import Mock, patch

from bs4 import BeautifulSoup
from refill.transforms import FillRef

from ._helpers import ContextTestCase


class TestArchiveURLStatus(ContextTestCase):
    def test_unknown_status_keeps_reference_and_continues(self):
        original = (
            "[https://example.org/a A] "
            "{{Webarchive|url=https://web.archive.org/a|date=2024-01-02}}"
        )
        with patch("refill.transforms.fillref.DefaultChain", []):
            self.apply(
                FillRef(self.context),
                f"<ref>{original}</ref><ref>[https://example.org/b B]</ref>",
            )
        result = self.context.getResult()
        self.assertIn(f"<ref>{original}</ref>", result["wikicode"])
        self.assertIn(
            "{{Cite web|url=https://example.org/b|title=B}}", result["wikicode"]
        )
        self.assertEqual(result["errors"][0]["type"], "UnknownArchiveStatusError")

    def test_verified_live_and_dead_archive_sources(self):
        def observe(citation):
            code = 200 if citation.url.endswith("/a") else 410
            citation.raw["url_status_observation"] = (citation.url, citation.url, code)
            if code == 200:
                citation.raw["soup"] = BeautifulSoup(
                    "<title>Article A</title>", "html.parser"
                )

        provider = Mock()
        provider.apply.side_effect = observe
        archive = "{{Webarchive|url=https://web.archive.org/a|date=2024-01-02}}"
        source = f"<ref>[https://example.org/a A] {archive}</ref>"
        source += f"<ref>[https://example.org/b B] {archive}</ref>"
        with patch("refill.transforms.fillref.DefaultChain", [provider]):
            self.apply(FillRef(self.context), source)
        result = self.context.getResult()
        self.assertIn("|url-status=live|", result["wikicode"])
        self.assertIn("|url-status=dead|", result["wikicode"])
        self.assertEqual(result["errors"], [])
