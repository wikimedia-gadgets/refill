"""Exercise combinations of editor-authored markup using fixed metadata."""

import unittest
from unittest.mock import patch

from hypothesis import given, settings
from hypothesis import strategies as st
from refill.models import Context
from refill.transforms import FillExternal, FillRef, MergeRef


def transform(text):
    ctx = Context()
    ctx.transforms = [MergeRef(ctx), FillRef(ctx), MergeRef(ctx), FillExternal(ctx)]
    with (
        ctx.executor,
        patch("refill.transforms.fillref.DefaultChain", []),
        patch("refill.transforms.fillexternal.DefaultChain", []),
    ):
        ctx.applyTransforms(text)
        return ctx.getResult()


class ArticleTests(unittest.TestCase):
    @settings(max_examples=300, derandomize=True, deadline=None, print_blob=True)
    @given(
        name=st.sampled_from(["x", "a1", "Café", "two words", "参考"]),
        group=st.sampled_from(["", ' group="notes"', ' group="α"']),
        title=st.sampled_from(["A report", "São Paulo", "東京", "A & B", "Das Café"]),
        number=st.integers(min_value=1, max_value=9999),
        prefix=st.sampled_from(
            [
                "Before <!-- comment --> ",
                "{{lang|fr|{{small|texte}}}}\n",
                "<nowiki><ref>https://example.org/x</ref></nowiki>",
                "Existing RFLc9LFR and RFLe1LFR ",
                "e\u0301 / é ",
            ]
        ),
        protected=st.sampled_from(
            [
                "{{cite book|last=Li|year=2000|title=Book|isbn=0-306-40615-2}}",
                "{{Cite web|url=https://example.org|title=One|title=Two}}",
                "{{Cite journal|doi=10.1/abc|date=2020-04|author=Bea}}",
                "{{cite web|url=https://example.org|archive-url=https://example.org/old}}",
                "Unfinished {{citation",
            ]
        ),
    )
    def test_exact_output_and_second_pass(
        self, name, group, title, number, prefix, protected
    ):
        url = f"https://example.org/{number}"
        attributes = f' name="{name}"{group}'
        reuse = f"<ref{attributes}/>"
        suffix = f"{reuse} <ref>{protected}</ref>\n{{{{Reflist}}}}"
        bare = f"<ref{attributes}>[{url} {title}]</ref>"
        filled = f"<ref{attributes}>{{{{Cite web|url={url}|title={title}}}}}</ref>"
        text = prefix + bare + " and " + bare + suffix
        expected = prefix + filled + " and " + reuse + suffix
        for _ in range(2):
            result = transform(text)
            self.assertEqual(result["errors"], [])
            self.assertEqual(result["wikicode"], expected)
            text = result["wikicode"]


if __name__ == "__main__":
    unittest.main()
