import unittest
from unittest.mock import Mock, patch

from refill.dataparsers import Citoid

from ._helpers import parsed_citation


class TestCitoid(unittest.TestCase):
    @patch("refill.dataparsers.citoid.session.get")
    def test_maps_response_fields_and_article_type(self, get):
        get.return_value = Mock(status_code=200)
        get.return_value.json.return_value = [
            {
                "itemType": "journalArticle",
                "title": "A paper",
                "author": ["Alice"],
                "publicationTitle": "A journal",
            }
        ]
        citation = parsed_citation("https://example.org/article")
        Citoid().apply(citation)
        self.assertEqual(citation.type, "journalArticle")
        self.assertEqual(citation.title, "A paper")
        self.assertEqual(citation.authors, ["Alice"])
        self.assertEqual(citation.journal, "A journal")
        get.assert_called_once_with(
            Citoid.ENDPOINT + "/mediawiki/https%3A%2F%2Fexample.org%2Farticle"
        )

    @patch("refill.dataparsers.citoid.session.get")
    def test_skips_corrupted_values_and_url_as_title(self, get):
        get.return_value = Mock(status_code=200)
        get.return_value.json.return_value = [
            {
                "itemType": "webpage",
                "url": "https://example.org/",
                "title": "https://example.org/",
                "author": ["Bad\ufffdname"],
            }
        ]
        citation = parsed_citation("https://example.org/")
        Citoid().apply(citation)
        self.assertEqual(citation.title, "")
        self.assertEqual(citation.authors, [])

    @patch("refill.dataparsers.citoid.session.get")
    def test_skips_template_markup_in_mapped_fields(self, get):
        cases = [
            ("title", "Bad {{x}}", "title", "Original title"),
            ("title", "Bad {{template", "title", "Original title"),
            ("title", "Bad template}}", "title", "Original title"),
            ("date", "{{date|2020}}", "date", None),
            ("author", [["Jane", "{{Smith}}"]], "authors", []),
            ("author", [["Jane{", "{Smith"]], "authors", []),
        ]
        for field, value, citation_field, expected in cases:
            with self.subTest(field=field, value=value):
                get.return_value = Mock(status_code=200)
                get.return_value.json.return_value = [
                    {"itemType": "webpage", field: value, "publisher": "Publisher"}
                ]
                citation = parsed_citation("https://example.org/article")
                citation.title = "Original title"

                Citoid().apply(citation)

                self.assertEqual(citation[citation_field], expected)
                self.assertEqual(citation.publisher, "Publisher")

    @patch("refill.dataparsers.citoid.session.get")
    def test_accepts_single_braces_in_valid_values(self, get):
        get.return_value = Mock(status_code=200)
        get.return_value.json.return_value = [
            {
                "itemType": "webpage",
                "title": "A {valid} title",
                "author": [["Jane", "Smith"]],
                "date": "2020-01-02",
            }
        ]
        citation = parsed_citation("https://example.org/article")

        Citoid().apply(citation)

        self.assertEqual(citation.title, "A {valid} title")
        self.assertEqual(citation.authors, [["Jane", "Smith"]])
        self.assertEqual(citation.date.isoformat(), "2020-01-02")

    @patch("refill.dataparsers.citoid.session.get")
    def test_strips_optional_pmc_prefix(self, get):
        for value in ("PMC7784226", "pmc7784226", "7784226"):
            with self.subTest(value=value):
                get.return_value = Mock(status_code=200)
                get.return_value.json.return_value = [
                    {"itemType": "journalArticle", "PMCID": value}
                ]
                citation = parsed_citation("https://example.org/article")

                Citoid().apply(citation)

                self.assertEqual(citation.pmc, "7784226")

    @patch("refill.dataparsers.citoid.session.get")
    def test_unsupported_domain_is_not_requested(self, get):
        citation = parsed_citation("https://www.jstor.org/stable/123")
        Citoid().apply(citation)
        get.assert_not_called()

    @patch("refill.dataparsers.citoid.session.get")
    def test_non_200_response_is_ignored(self, get):
        get.return_value.status_code = 503
        citation = parsed_citation("https://example.org/")
        self.assertIs(Citoid().apply(citation), citation)
        self.assertEqual(citation.title, "")

    @patch("refill.dataparsers.citoid.session.get")
    def test_keeps_good_fields_around_malformed_fields(self, get):
        get.return_value.status_code = 200
        get.return_value.json.return_value = [
            {
                "itemType": "journalArticle",
                "title": "ShieldSquare Captcha",
                "date": {"value": "unknown"},
                "pages": 42,
                "url": "https://example.org/other",
                "publisher": "Press",
            }
        ]
        citation = parsed_citation("https://example.org/a%2Fb")
        citation.title = "Editor title"
        citation.freezeOriginal()
        Citoid().apply(citation)
        self.assertEqual(citation.title, "Editor title")
        self.assertEqual(citation.url, "https://example.org/a%2Fb")
        self.assertEqual(citation.publisher, "Press")
        self.assertIn("a%252Fb", get.call_args.args[0])

    @patch("refill.dataparsers.citoid.session.get")
    def test_empty_or_invalid_responses_leave_citation_unchanged(self, get):
        get.return_value.status_code = 200
        for items in ([], {}, [{}], [None]):
            with self.subTest(items=items):
                get.return_value.json.return_value = items
                citation = parsed_citation("https://example.org/article")
                self.assertIs(Citoid().apply(citation), citation)
                self.assertFalse(citation.title)

    @patch("refill.dataparsers.citoid.session.get")
    def test_rejects_bad_provider_title_without_losing_other_fields(self, get):
        get.return_value.status_code = 200
        get.return_value.json.return_value = [
            {"itemType": "webpage", "title": "  Log In  ", "publisher": "Press"}
        ]
        citation = parsed_citation("https://example.org/article")
        Citoid().apply(citation)
        self.assertFalse(citation.title)
        self.assertEqual(citation.publisher, "Press")

    @patch("refill.dataparsers.citoid.session.get")
    def test_preserves_an_editor_title_that_matches_the_provider_blocklist(self, get):
        get.return_value.status_code = 200
        get.return_value.json.return_value = [
            {"itemType": "webpage", "title": "Alternative title"}
        ]
        citation = parsed_citation("https://example.org/article")
        citation.title = "Log In"
        citation.freezeOriginal()
        Citoid().apply(citation)
        self.assertEqual(citation.title, "Log In")

    def test_name_shape(self):
        for invalid in (
            "",
            "  ",
            [],
            ["", ""],
            ["A", "B", "C"],
            ["A", None],
            ["A", "\ud800"],
        ):
            with self.subTest(invalid=invalid):
                self.assertFalse(Citoid._valid_name(invalid))
        for valid in ("3M", ["", "Smith"], ["Anne", "Smith"], ["李"]):
            with self.subTest(valid=valid):
                self.assertTrue(Citoid._valid_name(valid))
