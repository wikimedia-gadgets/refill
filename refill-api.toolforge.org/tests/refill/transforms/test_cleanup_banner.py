from unittest.mock import patch

from refill.transforms import FillExternal, FillRef

from ._helpers import ContextTestCase


class TestCleanupBanner(ContextTestCase):
    def test_skipped_references_with_unresolved_locators_keep_banner(self):
        for reference in (
            "See https://example.org/a",
            "{{Cite web|url=https://example.org/a|title= |language=en}}",
            "{{Cite journal|doi=10.1234/a|language=en}}",
        ):
            with self.subTest(reference=reference):
                banner = "{{ Linkrot }}"
                text = f"{banner}<ref>{reference}</ref><ref>[https://example.org/b B]</ref>"
                with patch("refill.transforms.fillref.DefaultChain", []):
                    result = self.apply(FillRef(self.context), text)
                self.assertIn("{{ Linkrot }}", result)
                self.assertIn("{{Cite web|url=https://example.org/b|title=B}}", result)

    def test_titled_skipped_reference_allows_banner_removal(self):
        text = (
            "{{Linkrot}}<ref>{{Cite_web|url=https://example.org/a|title=A|language=en}}</ref>"
            "<ref>[https://example.org/b B]</ref>"
        )
        with patch("refill.transforms.fillref.DefaultChain", []):
            result = self.apply(FillRef(self.context), text)
        self.assertNotIn("{{Linkrot}}", result)

    def test_final_external_links_determine_if_banner_is_removed(self):
        text = "{{Linkrot}}<ref>[https://example.org/a A]</ref> https://example.org/b"
        for title in ("", "B"):
            with self.subTest(title=title):
                self.context.transforms = [
                    FillRef(self.context),
                    FillExternal(self.context),
                ]
                with (
                    patch("refill.transforms.fillref.DefaultChain", []),
                    patch.object(FillExternal, "_fulfill", return_value=title),
                ):
                    self.context.applyTransforms(text)
                self.assertEqual("{{Linkrot}}" in str(self.context.wikicode), not title)

    def test_banner_stays_without_reference_rewrites(self):
        with patch("refill.transforms.fillref.DefaultChain", []):
            result = self.apply(FillRef(self.context), "{{Linkrot}}")
        self.assertEqual(result, "{{Linkrot}}")

    def test_nested_link_and_comment_only_title_keep_banner(self):
        for unresolved in (
            "<div>https://example.org/unresolved</div>",
            "<ref>{{Cite web|url=https://example.org/unresolved|title=<!-- missing -->}}</ref>",
        ):
            with self.subTest(unresolved=unresolved):
                text = (
                    "{{Linkrot}}"
                    + unresolved
                    + "<ref>[https://example.org/ok OK]</ref>"
                )
                with patch("refill.transforms.fillref.DefaultChain", []):
                    self.assertIn(
                        "{{Linkrot}}", self.apply(FillRef(self.context), text)
                    )

    def test_external_link_only_rewrite_can_clear_banner(self):
        self.context.transforms = [FillRef(self.context), FillExternal(self.context)]
        with patch.object(FillExternal, "_fulfill", return_value="Title"):
            self.context.applyTransforms("{{Linkrot}}https://example.org/a")
        self.assertEqual(str(self.context.wikicode), "[https://example.org/a Title]")
