from unittest.mock import patch

from refill.transforms import FillExternal, FillRef, MergeRef

from ._helpers import ContextTestCase

REPAIRED_REF = "<ref>[https://example.org/repaired Repaired]</ref>"
CLEANUP_BANNER = "{{ Linkrot }}"


class TestFillRefCleanup(ContextTestCase):
    def test_final_cleanup_sees_outcome_of_external_link_pass(self):
        url = "https://example.org/unlabeled"
        for title, keep_banner in (("External title", False), ("", True)):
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
                    self.context.applyTransforms(
                        f"{CLEANUP_BANNER} {REPAIRED_REF} {url}"
                    )
                result = self.context.getResult()["wikicode"]
                self.assertEqual(CLEANUP_BANNER in result, keep_banner)
                if title:
                    self.assertIn(f"[{url} {title}]", result)

    def test_unresolved_urls_in_skipped_references_keep_banner(self):
        for reference in (
            "See https://example.org/a",
            "{{Cite web|url=https://example.org/a|title= |language=en}}",
            "{{Example|url=https://example.org/a}}",
            "{{Example|source={{Wrapper|https://example.org/a}}}}",
        ):
            with self.subTest(reference=reference):
                text = f"{CLEANUP_BANNER} <ref>{reference}</ref>{REPAIRED_REF}"
                with patch("refill.transforms.fillref.DefaultChain", []):
                    result = self.apply(FillRef(self.context), text)
                self.assertIn(CLEANUP_BANNER, result)
                self.assertIn(f"<ref>{reference}</ref>", result)
                self.assertIn(
                    "{{Cite web|url=https://example.org/repaired|title=Repaired}}",
                    result,
                )

    def test_titled_skipped_citation_allows_cleanup(self):
        reference = "{{Cite news|url=https://example.org/a|title=A|language=en}}"
        with patch("refill.transforms.fillref.DefaultChain", []):
            result = self.apply(
                FillRef(self.context),
                f"{CLEANUP_BANNER} <ref>{reference}</ref>{REPAIRED_REF}",
            )
        self.assertNotIn(CLEANUP_BANNER, result)
        self.assertIn(f"<ref>{reference}</ref>", result)
