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
