from refill.transforms import MergeRef

from ._helpers import ContextTestCase


class TestMergeRefNFC(ContextTestCase):
    def test_canonical_group_names_and_reference_names_match(self):
        text = (
            '<ref group="Café" name="Résumé">Source</ref>'
            '<ref group="Cafe\u0301" name="Re\u0301sume\u0301">Source</ref>'
            '<ref group="Cafe\u0301" name="Re\u0301sume\u0301"/>'
        )
        self.apply(MergeRef(self.context), text)
        tags = self.context.wikicode.filter_tags()
        self.assertFalse(tags[0].self_closing)
        self.assertTrue(tags[1].self_closing)
        self.assertEqual(str(tags[1].get("name").value), "Résumé")
        self.assertTrue(tags[2].self_closing)

    def test_template_and_continuation_targets_use_nfc_keys(self):
        for reuse in ("{{R|Cafe\u0301}}", '<ref follow="Cafe\u0301">More</ref>'):
            with self.subTest(reuse=reuse):
                text = '<ref name="Café">Source</ref><ref>Source</ref>' + reuse
                self.apply(MergeRef(self.context), text)
                tags = self.context.wikicode.filter_tags()
                self.assertFalse(tags[1].self_closing)
                self.assertFalse(tags[1].has("name"))

    def test_nfc_does_not_merge_distinct_external_identifiers(self):
        text = (
            "<ref>https://example.org/Café</ref>"
            "<ref>https://example.org/Cafe\u0301</ref>"
        )
        self.assertEqual(self.apply(MergeRef(self.context), text), text)

    def test_reference_names_remain_case_sensitive(self):
        text = '<ref name="É">One</ref><ref name="é">Two</ref>'
        self.assertEqual(self.apply(MergeRef(self.context), text), text)
