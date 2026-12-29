import unittest
from datetime import date

from refill.utils import Utils


class TestUtils(unittest.TestCase):
    def test_protect_and_restore_only_original_markers(self):
        protected = Utils.protectMarkers("old RFLc2LFR", "unique")
        self.assertEqual(Utils.unmarkWikicode(protected + " RFLc3LFR"), protected + " ")
        self.assertEqual(Utils.unprotectMarkers(protected, "unique"), "old RFLc2LFR")

    def test_english_date_formats(self):
        class StrictDate(date):
            def strftime(self, fmt):
                if "%=" in fmt:
                    raise ValueError("Unsupported platform-specific date directive")
                return super().strftime(fmt)

        value = StrictDate(2001, 2, 3)
        self.assertEqual(Utils.formatDate(value, "en", "mdy"), "February 3, 2001")
        self.assertEqual(Utils.formatDate(value, "en", "dmy"), "3 February 2001")
        self.assertEqual(Utils.formatDate(value, "en", "numeric"), "2001-02-03")

    def test_default_date_format_is_iso_across_languages(self):
        cases = [
            ("hr", date(2015, 6, 17), "2015-06-17"),
            ("hr", date(2013, 1, 5), "2013-01-05"),
            ("nl", date(2007, 11, 19), "2007-11-19"),
            ("ru", date(2019, 6, 8), "2019-06-08"),
            ("uk", date(2011, 7, 9), "2011-07-09"),
            ("en", date(2001, 2, 3), "2001-02-03"),
        ]
        for lang, value, expected in cases:
            with self.subTest(lang=lang, value=value):
                self.assertEqual(Utils.formatDate(value, lang), expected)

    def test_unrecognized_date_format_uses_default(self):
        self.assertEqual(
            Utils.formatDate(date(2001, 2, 3), "en", "other"), "2001-02-03"
        )
        self.assertEqual(Utils.formatDate(date(2001, 2, 3), "hr", "dmy"), "2001-02-03")

    def test_template_name_whitespace_and_capitalization(self):
        self.assertEqual(Utils.homogenizeTemplateName("  cite web  "), "Cite web")
        self.assertEqual(Utils.homogenizeTemplateName("   "), "")
