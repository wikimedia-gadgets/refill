from unittest.mock import patch

from refill.transforms import FillExternal, FillRef, MergeRef

from ._helpers import ContextTestCase


class TestCleanupBanner(ContextTestCase):
    def test_skipped_references_with_unresolved_locators_keep_banner(self):
        for reference in (
            "See https://example.org/a",
            "{{Cite web|url=https://example.org/a|title= |language=en}}",
            "{{Example|url=https://example.org/a}}",
            "{{Example|source={{Wrapper|https://example.org/a}}}}",
            "{{Cite journal|doi=10.1234/a|language=en}}",
        ):
            with self.subTest(reference=reference):
                banner = "{{ Linkrot }}"
                text = f"{banner}<ref>{reference}</ref><ref>[https://example.org/b B]</ref>"
                with patch("refill.transforms.fillref.DefaultChain", []):
                    result = self.apply(FillRef(self.context), text)
                self.assertIn(banner, result)
                self.assertIn(f"<ref>{reference}</ref>", result)
                self.assertIn("{{Cite web|url=https://example.org/b|title=B}}", result)

    def test_titled_skipped_reference_allows_banner_removal(self):
        for reference in (
            "{{Cite_web|url=https://example.org/a|title=A|language=en}}",
            "{{Cite news|url=https://example.org/a|title=A|language=en}}",
        ):
            with self.subTest(reference=reference):
                text = (
                    "{{ Linkrot }}<ref>"
                    + reference
                    + "</ref><ref>[https://example.org/b B]</ref>"
                )
                with patch("refill.transforms.fillref.DefaultChain", []):
                    result = self.apply(FillRef(self.context), text)
                self.assertNotIn("{{ Linkrot }}", result)
                self.assertIn(f"<ref>{reference}</ref>", result)

    def test_final_external_links_determine_if_banner_is_removed(self):
        url = "https://example.org/b"
        text = "{{ Linkrot }}<ref>[https://example.org/a A]</ref> " + url
        for title, keep_banner in (("B", False), ("", True)):
            with self.subTest(title=title):
                external = FillExternal(self.context)
                self.context.transforms = [
                    MergeRef(self.context),
                    FillRef(self.context),
                    MergeRef(self.context),
                    external,
                ]
                with (
                    patch("refill.transforms.fillref.DefaultChain", []),
                    patch.object(external, "_fulfill", return_value=title),
                ):
                    self.context.applyTransforms(text)
                result = self.context.getResult()["wikicode"]
                self.assertEqual("{{ Linkrot }}" in result, keep_banner)
                self.assertIn("{{Cite web|url=https://example.org/a|title=A}}", result)
                if title:
                    self.assertIn(f"[{url} {title}]", result)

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

    def test_standalone_identifiers_and_ambiguous_urls_keep_banner(self):
        for ref in (
            "PMID: 12345<!-- source -->",
            "{{DOI|10.1234/example}}",
            "{{PMID|12345}}",
            "{{PMC|12345}}<!-- source -->",
            "{{arXiv|2401.12345}}",
            "{{Cite web|title=A|url=https://example.org/a|url=https://example.org/b}}",
            "{{Cite web|title=A|archiveurl=https://example.org/a|archive-url=https://example.org/b}}",
        ):
            with self.subTest(ref=ref):
                text = (
                    "{{Linkrot}}<ref>"
                    + ref
                    + "</ref><ref>[https://example.org/b B]</ref>"
                )
                with patch("refill.transforms.fillref.DefaultChain", []):
                    self.assertIn(
                        "{{Linkrot}}", self.apply(FillRef(self.context), text)
                    )

    def test_identifier_in_prose_does_not_keep_banner(self):
        text = "{{Linkrot}}<ref>Article title. {{PMID|12345}}</ref><ref>[https://example.org/b B]</ref>"
        with patch("refill.transforms.fillref.DefaultChain", []):
            self.assertNotIn("{{Linkrot}}", self.apply(FillRef(self.context), text))
