import mwparserfromhell
from refill.transforms import MergeRef

from ._helpers import ContextTestCase


class TestMergeRef(ContextTestCase):
    def test_identical_unnamed_references_are_merged(self):
        result = self.apply(
            MergeRef(self.context), "<ref>Same</ref> and <ref>Same</ref>"
        )
        parsed = mwparserfromhell.parse(result)
        refs = parsed.filter_tags()
        self.assertEqual(len(refs), 2)
        self.assertEqual(str(refs[0].get("name").value), "auto")
        self.assertEqual(str(refs[0].contents), "Same")
        self.assertEqual(str(refs[1].get("name").value), "auto")
        self.assertTrue(refs[1].self_closing)

    def test_existing_name_is_reused_and_unique_reference_preserved(self):
        result = self.apply(
            MergeRef(self.context),
            '<ref name="source">Same</ref> <ref>Same</ref> <ref>Different</ref>',
        )
        refs = mwparserfromhell.parse(result).filter_tags()
        self.assertEqual(str(refs[1].get("name").value), "source")
        self.assertTrue(refs[1].self_closing)
        self.assertFalse(refs[2].has("name"))
        self.assertEqual(str(refs[2].contents), "Different")

    def test_different_contents_sharing_name_do_not_remain_conflicting(self):
        result = self.apply(
            MergeRef(self.context),
            '<ref name="x">Short</ref> <ref name="x">Longer</ref>',
        )
        refs = mwparserfromhell.parse(result).filter_tags()
        self.assertEqual(str(refs[0].get("name").value), "x")
        self.assertFalse(refs[1].has("name"))

    def test_generated_name_avoids_existing_names(self):
        result = self.apply(
            MergeRef(self.context),
            '<ref name="auto">Unique</ref> <ref>Same</ref> <ref>Same</ref>',
        )
        refs = mwparserfromhell.parse(result).filter_tags()
        self.assertEqual(str(refs[1].get("name").value), "auto1")
        self.assertEqual(str(refs[2].get("name").value), "auto1")

    def test_self_closing_references_follow_merged_names(self):
        inputWikitext = (
            '<ref>A</ref> <ref name="x">A</ref> '
            '<ref name="long"/> <ref name="long">A</ref>'
        )
        expectedWikitext = (
            '<ref name="x">A</ref> <ref name="x"/> <ref name="x"/> <ref name="x"/>'
        )
        result = self.apply(MergeRef(self.context), inputWikitext)
        self.assertEqual(result, expectedWikitext)

    def test_group_identity_and_unresolved_reuses_are_preserved(self):
        text = '<ref group="notes">Same</ref><ref>Same</ref><ref name="unresolved"/>'
        self.assertEqual(self.apply(MergeRef(self.context), text), text)

    def test_retargets_alias_only_in_its_group_and_breaks_name_ties(self):
        text = (
            '<ref group="n" name="bb">Same</ref><ref group="n" name="aa">Same</ref>'
            '<ref group="n" name="bb"/><ref name="bb">Other</ref><ref name="bb"/>'
        )
        expected = (
            '<ref group="n" name="aa">Same</ref><ref group="n" name="aa"/>'
            '<ref group="n" name="aa"/><ref name="bb">Other</ref><ref name="bb"/>'
        )
        self.assertEqual(self.apply(MergeRef(self.context), text), expected)

    def test_template_reuse_preserves_its_definition_only_in_its_group(self):
        text = (
            '<ref group="n" name="bb">Same</ref><ref group="n" name="aa">Same</ref>'
            "{{r|g=n|n1=bb}}"
            '<ref name="bb">Same</ref><ref name="aa">Same</ref>'
        )
        expected = (
            '<ref group="n" name="bb">Same</ref><ref group="n" name="aa">Same</ref>'
            "{{r|g=n|n1=bb}}"
            '<ref name="aa">Same</ref><ref name="aa"/>'
        )
        self.assertEqual(self.apply(MergeRef(self.context), text), expected)

    def test_template_reuse_reserves_a_generated_name_without_a_definition(self):
        text = "{{r|auto}}<ref>Same</ref><ref>Same</ref>"
        expected = '{{r|auto}}<ref name="auto1">Same</ref><ref name="auto1"/>'
        self.assertEqual(self.apply(MergeRef(self.context), text), expected)

    def test_merge_retains_review_markers_from_collapsed_references(self):
        context = self.context
        context.wikicode = mwparserfromhell.parse(
            "<ref>RFLc0LFRSame</ref><ref>RFLc1LFRSame</ref>"
        )
        transform = MergeRef(context)
        context.currentTransform = transform
        context.transforms = [transform]
        transform.apply(context.wikicode)
        result = context.getResult()
        self.assertIn("RFLc0LFR", result["markedWikicode"])
        self.assertIn("RFLc1LFR", result["markedWikicode"])
        self.assertEqual(
            result["wikicode"], '<ref name="auto">Same</ref><ref name="auto"/>'
        )

    def test_duplicate_identity_attributes_prevent_retargeting(self):
        for ambiguous in (
            '<ref name="first" NAME="second"/>',
            '<ref group="a" GROUP="b" name="first"/>',
            '<ref follow="first" FOLLOW="second">Continuation</ref>',
            '<ref extends="first" EXTENDS="second">Extension</ref>',
        ):
            with self.subTest(ambiguous=ambiguous):
                text = '<ref name="first">Source</ref><ref>Source</ref>' + ambiguous
                self.assertEqual(self.apply(MergeRef(self.context), text), text)
