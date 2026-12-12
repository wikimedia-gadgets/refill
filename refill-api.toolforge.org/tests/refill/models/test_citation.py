import unittest
from datetime import date

from refill.models import Citation


class TestCitation(unittest.TestCase):
    def test_string_values_are_trimmed_and_dates_and_integers_are_parsed(self):
        citation = Citation(title="  Title  ", date="1 January 2000", year="2000")
        self.assertEqual(citation.title, "Title")
        self.assertEqual(citation.date, date(2000, 1, 1))
        self.assertEqual(citation.year, 2000)

    def test_rejects_unknown_fields_and_invalid_values(self):
        with self.assertRaises(NameError):
            Citation(unknown="value")
        with self.assertRaises(ValueError):
            Citation(year="not a number")
        with self.assertRaises(ValueError):
            Citation(date="not a date")
        with self.assertRaises(ValueError):
            Citation(authors="not a list")

    def test_page_range_and_explicit_pages_override(self):
        citation = Citation(pagefrom=3, pageto=5)
        self.assertEqual(citation.pages, "3-5")
        citation.pages = "vii-x"
        self.assertEqual(citation.pages, "vii-x")
        self.assertNotIn("pagefrom", citation)
        self.assertNotIn("pageto", citation)

    def test_computed_pages_are_strings_and_do_not_change_citation_state(self):
        for endpoints in (
            {"pagefrom": 12},
            {"pageto": 12},
            {"pagefrom": 12, "pageto": 12},
        ):
            with self.subTest(endpoints=endpoints):
                citation = Citation(**endpoints)
                self.assertEqual(citation.pages, "12")
                self.assertEqual(citation["pages"], "12")
                self.assertEqual(citation, Citation(**endpoints))
                for endpoint in endpoints:
                    del citation[endpoint]
                self.assertNotIn("pages", citation)

    def test_original_and_derived_fields_after_freeze(self):
        citation = Citation(url="https://example.org")
        citation.freezeOriginal()
        citation.title = "Derived title"
        self.assertTrue(citation.isOriginal("url"))
        self.assertTrue(citation.isDerived("title"))
        self.assertTrue(citation.isLocatable())

    def test_merge_and_author_mutation(self):
        citation = Citation(title="Old", authors=["Alice"])
        citation.addAuthor("Bob")
        citation.removeAuthor("Alice")
        citation.merge(Citation(title="New"))
        self.assertEqual(citation.title, "New")
        self.assertEqual(citation.authors, ["Bob"])

    def test_locator_and_iteration_ignore_empty_fields(self):
        citation = Citation()
        self.assertFalse(citation.isLocatable())
        citation.doi = "10.1/example"
        self.assertTrue(citation.isLocatable())
        self.assertEqual(
            dict(list(citation)), {"type": "webpage", "doi": "10.1/example"}
        )

    def test_direct_dict_conversion_and_unknown_attributes(self):
        citation = Citation(doi="10.1/example")
        self.assertEqual(dict(citation), {"type": "webpage", "doi": "10.1/example"})
        self.assertFalse(hasattr(citation, "absent"))
        with self.assertRaisesRegex(NameError, "Invalid field: absent"):
            citation["absent"]

    def test_copy_for_enrichment_isolates_metadata_and_shares_downloads(self):
        citation = Citation(title="Title", authors=[["First", "Last"]])
        downloaded, soup = object(), object()
        citation.raw.update(
            {"downloaded": downloaded, "soup": soup, "nested": {"parts": ["a"]}}
        )
        citation.freezeOriginal()

        candidate = citation.copy_for_enrichment()
        candidate.title = "Changed"
        candidate.authors[0][0] = "Changed"
        candidate.raw["nested"]["parts"].append("b")

        self.assertEqual(citation.title, "Title")
        self.assertEqual(citation.authors, [["First", "Last"]])
        self.assertEqual(citation.raw["nested"], {"parts": ["a"]})
        self.assertIs(candidate.raw["downloaded"], downloaded)
        self.assertIs(candidate.raw["soup"], soup)
        self.assertTrue(candidate.isOriginal("title"))
        self.assertFalse(candidate.isOriginal("website"))
