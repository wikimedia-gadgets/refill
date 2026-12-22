from refill.transforms import MergeRef

from ._helpers import ContextTestCase


class TestMergeRefContinuations(ContextTestCase):
    def test_continuation_targets_are_reserved_in_their_group(self):
        text = (
            '<ref follow="auto">continuation</ref>'
            '<ref extends="auto1">extension</ref>'
            "<ref>Source A</ref><ref>Source A</ref>"
            '<ref group="other">Source B</ref><ref group="other">Source B</ref>'
        )
        self.apply(MergeRef(self.context), text)
        tags = self.context.wikicode.filter_tags()
        self.assertFalse(tags[0].has("name"))
        self.assertFalse(tags[1].has("name"))
        self.assertEqual(str(tags[2].get("name").value), "auto2")
        self.assertEqual(str(tags[3].get("name").value), "auto2")
        self.assertTrue(tags[3].self_closing)
        self.assertEqual(str(tags[4].get("name").value), "auto")
        self.assertEqual(str(tags[5].get("name").value), "auto")

    def test_mixed_case_attributes_reserve_the_group_and_target(self):
        text = (
            '<ref GROUP="other" FOLLOW="auto">continuation</ref>'
            '<ref group="other" EXTENDS="auto1">extension</ref>'
            '<ref group="other">Source</ref><ref group="other">Source</ref>'
        )
        expected = (
            '<ref GROUP="other" FOLLOW="auto">continuation</ref>'
            '<ref group="other" EXTENDS="auto1">extension</ref>'
            '<ref group="other" name="auto2">Source</ref>'
            '<ref group="other" name="auto2"/>'
        )
        self.assertEqual(self.apply(MergeRef(self.context), text), expected)
