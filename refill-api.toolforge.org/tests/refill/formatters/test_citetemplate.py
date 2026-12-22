import unittest
from datetime import date
from unittest.mock import Mock

from refill.formatters import CiteTemplate
from refill.models import Citation
from refill.utils import Parser


class TestCiteTemplate(unittest.TestCase):
    def setUp(self):
        context = Mock()
        context.getPage.return_value = False
        context.getDateFormat.return_value = "dmy"
        self.formatter = CiteTemplate(context)

    def test_web_citation_includes_title_url_and_formatted_date(self):
        citation = Citation(
            url="https://example.org", title="Example", date=date(2001, 2, 3)
        )
        self.assertEqual(
            self.formatter.format(citation),
            "{{Cite web|url=https://example.org|title=Example|date=3 February 2001}}",
        )

    def test_default_format_applies_to_all_citation_dates(self):
        self.formatter._ctx.getPage.return_value = Mock(site=Mock(lang="hr"))
        self.formatter._ctx.getDateFormat.return_value = False
        citation = Citation(
            title="Example",
            date=date(2015, 6, 17),
            archivedate=date(2016, 1, 5),
            accessdate=date(2025, 5, 1),
        )
        self.assertEqual(
            self.formatter.format(citation),
            "{{Cite web|title=Example|date=2015-06-17"
            "|archivedate=2016-01-05|accessdate=2025-05-01}}",
        )

    def test_explicit_status_survives_parse_and_format(self):
        ctx = Mock()
        ctx.getPage.return_value = False
        ctx.getDateFormat.return_value = False
        for param, expected in (("url-status=live", "live"), ("deadurl=y", "dead")):
            with self.subTest(param=param):
                text = (
                    "{{Cite web|url=https://example.org|title=A|" + param + "}}"
                    "{{Webarchive|url=https://web.archive.org/web/20200102000000/https://example.org|date=2020-01-02}}"
                )
                citation = Parser.parse(text)
                self.assertTrue(citation.isOriginal("deadurl"))
                self.assertIn(
                    "|url-status=" + expected, CiteTemplate(ctx).format(citation)
                )

    def test_article_includes_multiple_authors_and_archive(self):
        citation = Citation(
            type="journalArticle",
            title="Paper",
            authors=["Alice", "Bob"],
            archiveurl="https://archive.org/a",
            deadurl=True,
            journal="Journal",
        )
        result = self.formatter.format(citation)
        self.assertEqual(
            result,
            "{{Cite journal|archiveurl=https://archive.org/a|url-status=dead"
            "|title=Paper"
            "|author1=Alice|author2=Bob|journal=Journal}}",
        )

    def test_unknown_type_uses_web_fallback(self):
        citation = Citation(type="unknown", title="Title")
        self.assertEqual(self.formatter.format(citation), "{{Cite web|title=Title}}")

    def test_name_pairs_and_editors(self):
        citation = Citation(authors=[["Jane", "Smith"]], editors=["Editor"])
        self.assertEqual(
            self.formatter.format(citation),
            "{{Cite web|first=Jane|last=Smith|editor=Editor}}",
        )

    def test_single_component_author_and_editor_use_unsplit_parameters(self):
        citation = Citation(authors=[["Jane"]], editors=[["", "Smith"]])
        self.assertEqual(
            self.formatter.format(citation),
            "{{Cite web|author=Jane|editor=Smith}}",
        )

    def test_skips_empty_names_before_numbering(self):
        citation = Citation(
            authors=[[], ["Jane"], [" ", ""], ["Alex", "Smith"]],
            editors=[" ", ["Taylor"], []],
        )
        self.assertEqual(
            self.formatter.format(citation),
            "{{Cite web|author1=Jane|first2=Alex|last2=Smith|editor=Taylor}}",
        )

    def test_mixed_and_malformed_author_and_editor_components_keep_numbering(self):
        citation = Citation(
            authors=[None, ["  Ada ", " Lovelace "], [None, "Plato"], [" "]],
            editors=[["Grace", "Hopper"], 12, "  Aristotle  "],
        )
        self.assertEqual(
            self.formatter.format(citation),
            "{{Cite web|first1=Ada|last1=Lovelace|author2=Plato"
            "|editor-first1=Grace|editor-last1=Hopper|editor2=Aristotle}}",
        )
