import json
import threading
import time
from copy import deepcopy
from datetime import date
from io import BytesIO
from itertools import count
from unittest.mock import Mock, patch
from urllib.parse import quote_plus

from refill.dataparsers import ArXiv, Citoid, Download, Title
from refill.models import Citation
from refill.transforms import FillRef
from refill.utils import NoTitleError, Parser, Utils, session
from requests import RequestException, Response
from urllib3 import HTTPResponse

from ._helpers import ContextTestCase


class TestFillRef(ContextTestCase):
    def test_croatian_reference_uses_iso_date(self):
        self.context.attachPage(Mock(site=Mock(lang="hr")))
        inputWikitext = "<ref>https://ravnododna.com/denis-katanec-pejotl/</ref>"
        expectedWikitext = (
            "<ref>{{Cite web|url=https://ravnododna.com/denis-katanec-pejotl/"
            "|title=Denis Katanec Pejotl|date=2015-06-17}}</ref>"
        )
        parser = Mock()

        def add_metadata(citation):
            citation.title = "Denis Katanec Pejotl"
            citation.date = date(2015, 6, 17)

        parser.apply.side_effect = add_metadata
        with patch("refill.transforms.fillref.DefaultChain", [parser]):
            result = self.apply(FillRef(self.context), inputWikitext)
        self.assertEqual(Utils.unmarkWikicode(result), expectedWikitext)

    def test_deprecated_archive_references_are_preserved_and_reported(self):
        inputWikitext = (
            "{{bare URLs}}"
            "<ref>https://archive.is/abc</ref>"
            "<ref>[https://archive.ph/abc A title]</ref>"
            "<ref>{{Cite web|url=https://archive.md/abc|title=A}}</ref>"
            "<ref>[https://example.org A] {{Webarchive|url=https://archive.vn/abc}}</ref>"
        )
        expectedWikitext = inputWikitext
        with patch("refill.utils.session.get") as get:
            result = self.apply(FillRef(self.context), inputWikitext)
            get.assert_not_called()
        self.assertEqual(Utils.unmarkWikicode(result), expectedWikitext)
        self.assertEqual(
            [error["type"] for error in self.context.errors],
            ["DeprecatedArchiveError"] * 4,
        )

    def test_deprecated_archive_does_not_prevent_other_reference_repairs(self):
        inputWikitext = (
            "<ref>https://archive.today/abc</ref>"
            "<ref>[https://example.org Example]</ref>"
        )
        expectedWikitext = (
            "<ref>https://archive.today/abc</ref>"
            "<ref>{{Cite web|url=https://example.org|title=Example}}</ref>"
        )
        with patch("refill.transforms.fillref.DefaultChain", []):
            result = self.apply(FillRef(self.context), inputWikitext)
        self.assertEqual(Utils.unmarkWikicode(result), expectedWikitext)
        self.assertEqual(
            [error["type"] for error in self.context.errors],
            ["DeprecatedArchiveError"],
        )
        self.assertEqual(len(self.context.changes), 1)

    def test_complete_citation_with_deprecated_archive_is_not_reported(self):
        inputWikitext = (
            "{{bare URLs}}"
            "<ref>[https://example.org/a Example]</ref>"
            "<ref>{{Cite web|url=https://example.org/b|title=B|archive-url=https://archive.ph/xyz}}</ref>"
        )
        expectedWikitext = (
            "<ref>{{Cite web|url=https://example.org/a|title=Example}}</ref>"
            "<ref>{{Cite web|url=https://example.org/b|title=B|archive-url=https://archive.ph/xyz}}</ref>"
        )
        with patch("refill.transforms.fillref.DefaultChain", []):
            result = self.apply(FillRef(self.context), inputWikitext)
        self.assertEqual(Utils.unmarkWikicode(result), expectedWikitext)
        self.assertEqual(self.context.errors, [])

    def test_formats_citation_and_removes_cleanup_template(self):
        transform = FillRef(self.context)
        with patch("refill.transforms.fillref.DefaultChain", []):
            result = self.apply(
                transform, "{{bare URLs}} <ref>[https://example.org Example]</ref>"
            )
        self.assertNotIn("{{bare URLs}}", result)
        self.assertIn(
            "RFLc0LFR{{Cite web|url=https://example.org|title=Example}}", result
        )
        changes = self.context.getResult()["changes"]
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]["old"], "[https://example.org Example]")

    def test_preserves_authored_news_and_book_templates(self):
        text = (
            "<ref>{{Cite news|title=News|url=https://example.org/news}}</ref>"
            "<ref>{{Cite book|title=Book|url=https://example.org/book}}</ref>"
        )
        with patch("refill.transforms.fillref.DefaultChain", []):
            result = self.apply(FillRef(self.context), text)

        self.assertEqual(
            Utils.unmarkWikicode(result),
            "<ref>{{Cite news|url=https://example.org/news|title=News}}</ref>"
            "<ref>{{Cite book|url=https://example.org/book|title=Book}}</ref>",
        )
        self.assertEqual(len(self.context.changes), 2)

    def test_uses_news_and_book_types_from_provider(self):
        text = (
            "<ref>https://example.org/news</ref>" "<ref>https://example.org/book</ref>"
        )

        def supply_metadata(citation):
            if citation.url.endswith("/news"):
                citation.type = "newspaperArticle"
                citation.title = "News"
            else:
                citation.type = "book"
                citation.title = "Book"

        provider = Mock()
        provider.apply.side_effect = supply_metadata
        with patch("refill.transforms.fillref.DefaultChain", [provider]):
            result = self.apply(FillRef(self.context), text)

        self.assertEqual(
            Utils.unmarkWikicode(result),
            "<ref>{{Cite news|url=https://example.org/news|title=News}}</ref>"
            "<ref>{{Cite book|url=https://example.org/book|title=Book}}</ref>",
        )

    def test_missing_title_reports_error_and_keeps_cleanup_template(self):
        transform = FillRef(self.context)
        with patch("refill.transforms.fillref.DefaultChain", []):
            result = self.apply(
                transform, "{{bare URLs}} <ref>https://example.org</ref>"
            )
        self.assertIn("{{bare URLs}}", result)
        self.assertIn("RFLe0LFR", result)
        self.assertEqual(self.context.errors[0]["type"], "NoTitleError")

    def test_failed_references_count_as_processed_progress(self):
        inputWikitext = (
            "<ref>https://example.org/success</ref>"
            "<ref>https://example.org/failure</ref>"
        )
        parser = Mock()

        def add_title(citation):
            if citation.url.endswith("/success"):
                citation.title = "Example"

        parser.apply.side_effect = add_title
        with patch("refill.transforms.fillref.DefaultChain", [parser]), patch.object(
            self.context, "reportProgress", wraps=self.context.reportProgress
        ) as report_progress:
            self.apply(FillRef(self.context), inputWikitext)

        fetching = [
            call.args
            for call in report_progress.call_args_list
            if call.args[0] == "FETCHING"
        ]
        self.assertEqual([call[1] for call in fetching], [0.5, 1])
        self.assertEqual(fetching[-1][2]["count"], 1)
        self.assertEqual(len(self.context.errors), 1)

    def test_hung_reference_times_out_instead_of_stalling_the_job(self):
        inputWikitext = (
            "<ref>https://example.org/fast</ref><ref>https://example.org/hung</ref>"
        )
        release = threading.Event()
        self.addCleanup(release.set)
        parser = Mock()

        def add_title_or_hang(citation):
            if citation.url.endswith("/hung"):
                release.wait(30)
            else:
                citation.title = "Fast"

        parser.apply.side_effect = add_title_or_hang
        started = time.monotonic()
        with patch("refill.transforms.fillref.DefaultChain", [parser]), patch(
            "refill.transforms.fillref.FILL_TIMEOUT_SECONDS", 0.5
        ):
            result = self.apply(FillRef(self.context), inputWikitext)
        self.assertLess(time.monotonic() - started, 5)
        self.assertEqual(len(self.context.changes), 1)
        self.assertEqual(len(self.context.errors), 1)
        self.assertEqual(self.context.errors[0]["type"], "TimeoutError")
        self.assertIn("RFLe0LFR", result)
        self.assertEqual(
            self.context.transformMetadata["FillRef"]["percentage"],
            1,
        )

    def test_retrieved_citations_are_not_changed(self):
        transform = FillRef(self.context)
        with patch("refill.transforms.fillref.DefaultChain", []):
            result = self.apply(
                transform, "<ref>Retrieved [https://example.org Example]</ref>"
            )
        self.assertEqual(result, "<ref>Retrieved [https://example.org Example]</ref>")
        self.assertEqual(self.context.changes, [])

    def test_parser_error_is_returned_by_fulfill(self):
        transform = FillRef(self.context)
        parser = Mock()
        parser.apply.side_effect = ValueError("bad data")
        citation = Citation(url="https://example.org")
        with patch("refill.transforms.fillref.DefaultChain", [parser]):
            result = transform._fulfill(citation)
        self.assertFalse(result["successful"])
        self.assertEqual(str(result["error"]), "bad data")

    def test_fulfill_without_title_returns_no_title_error(self):
        transform = FillRef(self.context)
        citation = Citation(url="https://example.org")
        with patch("refill.transforms.fillref.DefaultChain", []):
            result = transform._fulfill(citation)
        self.assertIsInstance(result["error"], NoTitleError)

    def test_reports_only_marked_rewrites_and_errors_in_progress(self):
        task = Mock()
        snapshots = []
        task.update_state.side_effect = lambda *, state, meta: snapshots.append(
            deepcopy(meta)
        )
        self.context.attachTask(task)
        good = "[https://example.org/good Good]"
        bad = "[https://example.org/bad Bad]"
        inputWikitext = f"<ref>{good}</ref><ref>{bad}</ref>"
        transform = FillRef(self.context)
        real_format = transform.formatter.format
        collector_thread = threading.get_ident()

        def format_citation(citation):
            self.assertEqual(threading.get_ident(), collector_thread)
            if citation.url.endswith("/bad"):
                raise ValueError("Formatter failed")
            return real_format(citation)

        with (
            patch("refill.transforms.fillref.DefaultChain", []),
            patch("refill.models.context.monotonic", side_effect=count()),
            patch.object(transform.formatter, "format", side_effect=format_citation),
        ):
            self.apply(transform, inputWikitext)

        fetching = [
            meta
            for meta in snapshots
            if meta["transforms"].get("FillRef", {}).get("state") == "FETCHING"
        ]
        self.assertTrue(fetching)
        for meta in fetching:
            finished = round(meta["transforms"]["FillRef"]["percentage"] * 2)
            self.assertEqual(len(meta["changes"]) + len(meta["errors"]), finished)
            for index, change in enumerate(meta["changes"]):
                self.assertIn(
                    f'<ref>RFLc{index}LFR{change["new"]}</ref>', meta["markedWikicode"]
                )
                self.assertEqual(change["old"], good)
            for index, error in enumerate(meta["errors"]):
                self.assertEqual(error["type"], "ValueError")
                self.assertIn(f"<ref>RFLe{index}LFR{bad}</ref>", meta["markedWikicode"])
            self.assertEqual(
                Utils.unmarkWikicode(meta["markedWikicode"]), meta["wikicode"]
            )
        result = self.context.getResult()
        self.assertEqual(len(result["changes"]), 1)
        self.assertEqual(len(result["errors"]), 1)

    def test_parse_error_preserves_reference_and_keeps_processing(self):
        bad = "https://example.org/bad"
        inputWikitext = f"<ref>{bad}</ref><ref>[https://example.org/good Good]</ref>"
        expectedWikitext = (
            f"<ref>RFLe0LFR{bad}</ref>"
            "<ref>RFLc0LFR{{Cite web|url=https://example.org/good|title=Good}}</ref>"
        )
        with (
            patch("refill.transforms.fillref.DefaultChain", []),
            self.reject_bad_reference(bad),
        ):
            result = self.apply(FillRef(self.context), inputWikitext)
        self.assertEqual(result, expectedWikitext)
        self.assertEqual(self.context.errors[0]["type"], "ValueError")

    def test_progress_counts_parse_errors_before_fetches_finish(self):
        transform = FillRef(self.context)
        bad = "https://example.org/bad"
        good = "[https://example.org/good Good]"
        inputWikitext = f"<ref>{bad}</ref><ref>{good}</ref>"
        with (
            patch("refill.transforms.fillref.DefaultChain", []),
            self.reject_bad_reference(bad),
            patch.object(
                self.context, "reportProgress", wraps=self.context.reportProgress
            ) as progress,
        ):
            self.apply(transform, inputWikitext)

        self.assertEqual(
            [
                call.args[1:]
                for call in progress.call_args_list
                if call.args[0] == "FETCHING"
            ],
            [(0.5, {"count": 0}), (1.0, {"count": 1})],
        )

    @staticmethod
    def reject_bad_reference(bad):
        parse = Parser.parse

        def parse_reference(contents):
            if str(contents) == bad:
                raise ValueError("fixture parse failure")
            return parse(contents)

        return patch.object(Parser, "parse", side_effect=parse_reference)

    def test_malformed_webarchive_date_keeps_other_references_moving(self):
        bad = (
            "[https://example.org/bad Bad] "
            "{{Webarchive|url=https://web.archive.org/example|date=not-a-date}}"
        )
        text = f"<ref>{bad}</ref><REF>[https://example.org/good Good]</REF>"
        with patch("refill.transforms.fillref.DefaultChain", []):
            result = self.apply(FillRef(self.context), text)
        self.assertEqual(
            result,
            f"<ref>RFLe0LFR{bad}</ref>"
            "<REF>RFLc0LFR{{Cite web|url=https://example.org/good|title=Good}}</REF>",
        )
        self.assertEqual(self.context.errors[0]["type"], "MissingArchiveDateError")

    def test_html_and_citoid_rewrites_preserve_the_failed_reference(self):
        web = "https://example.com/report"
        journal = "https://example.com/journal"
        missing = "https://example.invalid/article"
        citoid = Citoid.ENDPOINT + "/mediawiki/"
        html_type = "text/html; charset=utf-8"
        json_type = "application/json"
        upstream = {
            (web, True): (200, html_type, "<title>Café report</title>".encode()),
            (journal, True): (200, html_type, b"<title>Publisher title</title>"),
            (missing, True): (404, html_type, b""),
            (citoid + quote_plus(web), False): (404, json_type, b"{}"),
            (citoid + quote_plus(missing), False): (404, json_type, b"{}"),
            (citoid + quote_plus(journal), False): (
                200,
                json_type,
                json.dumps(
                    [
                        {
                            "itemType": "journalArticle",
                            "url": journal,
                            "title": "Journal article",
                            "publicationTitle": "Fixture Journal",
                            "PMCID": "7784226",
                        }
                    ]
                ).encode(),
            ),
        }

        def get(url, *, stream=False):
            status, content_type, body = upstream[url, stream]
            response = Response()
            response.status_code = status
            response.url = url
            response.headers["Content-Type"] = content_type
            response.encoding = "utf-8"
            if stream:
                response.raw = HTTPResponse(body=BytesIO(body), preload_content=False)
            else:
                response._content = body
                response._content_consumed = True
            return response

        inputWikitext = f"<ref>{web}</ref>\n<ref>{missing}</ref>\n<ref>{journal}</ref>"
        expectedWikitext = (
            f"<ref>{{{{Cite web|url={web}|title=Café report|accessdate=January 2, 2026}}}}</ref>\n"
            f"<ref>{missing}</ref>\n"
            f"<ref>{{{{Cite journal|url={journal}|title=Journal article|journal=Fixture Journal"
            "|accessdate=January 2, 2026|pmc=7784226}}</ref>"
        )
        self.context.setPreferences({"addAccessDates": True})
        with (
            patch.object(session, "get", side_effect=get),
            patch.object(self.context, "getDateFormat", return_value="mdy"),
            patch("refill.transforms.fillref.date") as calendar,
        ):
            calendar.today.return_value = date(2026, 1, 2)
            self.apply(FillRef(self.context), inputWikitext)

        result = self.context.getResult()
        self.assertEqual(result["wikicode"], expectedWikitext)
        self.assertEqual(len(result["changes"]), 2)
        self.assertEqual(
            [error["type"] for error in result["errors"]], ["NoTitleError"]
        )
        self.assertIn(f"<ref>RFLe0LFR{missing}</ref>", result["markedWikicode"])

    def test_missing_capture_date_preserves_reference(self):
        reference = (
            "[https://example.org/a A] {{Webarchive|url=https://web.archive.org/a}}"
        )
        with patch("refill.transforms.fillref.DefaultChain", []):
            result = self.apply(
                FillRef(self.context),
                f"<ref>{reference}</ref><ref>[https://example.org/b B]</ref>",
            )
        self.assertIn(f"<ref>RFLe0LFR{reference}</ref>", result)
        self.assertIn("{{Cite web|url=https://example.org/b|title=B}}", result)
        self.assertEqual(self.context.errors[0]["type"], "MissingArchiveDateError")

    def test_malformed_capture_date_keeps_cleanup_banner(self):
        reference = (
            "[https://example.org/a A] "
            "{{Webarchive|url=https://web.archive.org/a|date=2024}}"
        )
        with patch("refill.transforms.fillref.DefaultChain", []):
            result = self.apply(
                FillRef(self.context),
                f"{{{{Linkrot}}}}<ref>{reference}</ref><ref>[https://example.org/b B]</ref>",
            )
        self.assertIn("{{Linkrot}}", result)
        self.assertIn(f"<ref>RFLe0LFR{reference}</ref>", result)
        self.assertIn("{{Cite web|url=https://example.org/b|title=B}}", result)
        self.assertEqual(self.context.errors[0]["type"], "MissingArchiveDateError")

    def test_identifier_only_archive_requires_capture_date(self):
        reference = (
            "{{Cite journal|doi=10.1234/test|title=Example}} "
            "{{Webarchive|url=https://web.archive.org/a}}"
        )
        with patch("refill.transforms.fillref.DefaultChain", []):
            result = self.apply(FillRef(self.context), f"<ref>{reference}</ref>")
        self.assertIn(f"<ref>RFLe0LFR{reference}</ref>", result)
        self.assertEqual(self.context.errors[0]["type"], "MissingArchiveDateError")

    def test_capture_date_from_wikitext_or_provider_is_accepted(self):
        for source in ("wikitext", "provider"):
            with self.subTest(source=source):
                archive = "https://web.archive.org/a"
                date_parameter = "|date=2024-01-02" if source == "wikitext" else ""
                reference = (
                    "[https://example.org/a A] "
                    f"{{{{Webarchive|url={archive}{date_parameter}}}}}"
                )
                provider = Mock()

                def supply_archive_evidence(citation):
                    # Keep the status determination independent of the date source.
                    citation.raw["url_status_observation"] = (
                        citation.url,
                        citation.url,
                        410,
                    )
                    if source == "provider":
                        citation.archivedate = date(2024, 1, 2)

                provider.apply.side_effect = supply_archive_evidence
                with patch("refill.transforms.fillref.DefaultChain", [provider]):
                    result = self.apply(
                        FillRef(self.context), f"<ref>{reference}</ref>"
                    )
                self.assertIn(f"|archiveurl={archive}", result)
                self.assertIn("|archivedate=2024-01-02", result)
                self.assertIn("RFLc", result)

    def test_relative_or_partial_dates_are_not_capture_dates(self):
        for value in ("today", "January 2024", "invalid-date"):
            with self.subTest(date=value):
                self.context.errors.clear()
                reference = (
                    "[https://example.org/a A] "
                    "{{Webarchive|url=https://web.archive.org/a|date=" + value + "}}"
                )
                with patch("refill.transforms.fillref.DefaultChain", []):
                    result = self.apply(
                        FillRef(self.context), f"<ref>{reference}</ref>"
                    )
                self.assertEqual(result, f"<ref>RFLe0LFR{reference}</ref>")
                self.assertEqual(
                    self.context.errors[0]["type"], "MissingArchiveDateError"
                )

    def test_optional_failure_rolls_back_metadata_and_later_provider_continues(self):
        def add_title(citation):
            citation.title = "Earlier title"
            citation.authors = [["Original", "Author"]]
            citation.raw["nested"] = {"parts": ["original"]}

        def fail(citation):
            citation.title = "Discard this title"
            citation.authors[0][0] = "Discard this name"
            citation.raw["ris"] = "Discard this RIS"
            citation.raw["nested"]["parts"].append("discard")
            raise RequestException("provider unavailable")

        def add_website(citation):
            self.assertNotIn("ris", citation.raw)
            self.assertEqual(citation.raw["nested"], {"parts": ["original"]})
            citation.website = "Later provider"

        chain = [Title(), Citoid(), ArXiv()]
        with (
            patch("refill.transforms.fillref.DefaultChain", chain),
            patch.object(chain[0], "apply", side_effect=add_title),
            patch.object(chain[1], "apply", side_effect=fail),
            patch.object(chain[2], "apply", side_effect=add_website),
        ):
            result = self.apply(FillRef(self.context), "<ref>https://example.org</ref>")

        self.assertEqual(
            Utils.unmarkWikicode(result),
            "<ref>{{Cite web|url=https://example.org|title=Earlier title"
            "|first=Original|last=Author|website=Later provider}}</ref>",
        )
        self.assertEqual(self.context.errors, [])

    def test_required_download_failure_is_reported(self):
        download = Download()
        reference = "[https://example.org Title]"
        with (
            patch("refill.transforms.fillref.DefaultChain", [download]),
            patch.object(download, "apply", side_effect=ValueError("fetch failed")),
        ):
            result = self.apply(FillRef(self.context), f"<ref>{reference}</ref>")

        self.assertIn(f"<ref>RFLe0LFR{reference}</ref>", result)
        self.assertEqual(self.context.errors[0]["type"], "ValueError")

    def test_optional_provider_defect_surfaces_as_a_reference_error(self):
        provider = Citoid()
        reference = "[https://example.org Title]"
        with (
            patch("refill.transforms.fillref.DefaultChain", [provider]),
            patch.object(provider, "apply", side_effect=TypeError("provider defect")),
        ):
            result = self.apply(FillRef(self.context), f"<ref>{reference}</ref>")
        self.assertIn(f"<ref>RFLe0LFR{reference}</ref>", result)
        self.assertEqual(self.context.errors[0]["type"], "TypeError")

    def test_optional_provider_data_error_preserves_original_reference_metadata(self):
        provider = Citoid()

        def fail(citation):
            citation.title = "Discard this title"
            raise ValueError("Invalid provider data")

        with (
            patch("refill.transforms.fillref.DefaultChain", [provider]),
            patch.object(provider, "apply", side_effect=fail),
        ):
            result = self.apply(
                FillRef(self.context), "<ref>[https://example.org Example]</ref>"
            )
        self.assertEqual(
            Utils.unmarkWikicode(result),
            "<ref>{{Cite web|url=https://example.org|title=Example}}</ref>",
        )
        self.assertEqual(self.context.errors, [])

    def test_titled_citations_can_use_identifiers_without_urls(self):
        self.context.setPreferences({"addAccessDates": True})
        for identifier in ("doi=10.1234/test", "pmid=123456", "pmc=123456"):
            with self.subTest(identifier=identifier):
                text = f"<ref>{{{{Cite journal|{identifier}|title=Example}}}}</ref>"
                with patch("refill.transforms.fillref.DefaultChain", []):
                    result = self.apply(FillRef(self.context), text)
                self.assertIn("RFLc", result)
                self.assertEqual(
                    Utils.unmarkWikicode(result),
                    f"<ref>{{{{Cite journal|title=Example|{identifier}" + "}}</ref>",
                )

    def test_identifier_still_requires_title(self):
        reference = "{{Cite journal|doi=10.1234/test}}"
        with patch("refill.transforms.fillref.DefaultChain", []):
            result = self.apply(FillRef(self.context), f"<ref>{reference}</ref>")
        self.assertIn(f"<ref>RFLe0LFR{reference}</ref>", result)
        self.assertEqual(self.context.errors[0]["type"], "NoTitleError")

    def test_cite_web_without_url_is_preserved(self):
        reference = "{{Cite web|doi=10.1234/test|title=Example}}"
        with patch("refill.transforms.fillref.DefaultChain", []):
            result = self.apply(FillRef(self.context), f"<ref>{reference}</ref>")
        self.assertEqual(result, f"<ref>RFLe0LFR{reference}</ref>")
        self.assertEqual(self.context.errors[0]["type"], "NoTitleError")

    def test_identifier_only_reference_uses_doi_or_ncbi_and_ris(self):
        self.context.setPreferences({"addAccessDates": True})
        for identifier, url, kwargs in (
            (
                "doi=10.1234/fixture",
                "https://doi.org/10.1234/fixture",
                {"headers": {"Accept": "application/x-research-info-systems"}},
            ),
            (
                "pmid=123456",
                "https://api.ncbi.nlm.nih.gov/lit/ctxp/v1/pmid",
                {"params": {"format": "ris", "id": "123456", "download": "true"}},
            ),
            (
                "pmc=654321",
                "https://api.ncbi.nlm.nih.gov/lit/ctxp/v1/pmc",
                {"params": {"format": "ris", "id": "654321", "download": "true"}},
            ),
        ):
            with self.subTest(identifier=identifier):
                response = Response()
                response.status_code = 200
                response._content = (
                    b"TY  - JOUR\nTI  - Fixture study\n"
                    b"T2  - Fixture journal\nVL  - 12\nIS  - 3\nER  - \n"
                )
                reference = "{{Cite journal|" + identifier + "}}"
                with patch("refill.utils.session.get", return_value=response) as get:
                    result = self.apply(
                        FillRef(self.context), f"<ref>{reference}</ref>"
                    )
                get.assert_called_once_with(url, **kwargs)
                self.assertIn("RFLc", result)
                self.assertEqual(
                    Utils.unmarkWikicode(result),
                    "<ref>{{Cite journal|title=Fixture study|journal=Fixture journal"
                    f"|volume=12|issue=3|{identifier}" + "}}</ref>",
                )

    def test_access_date_tracks_successfully_fetched_urls(self):
        source = "https://example.org/a"
        target = "http://example.org/a/"
        other = "https://example.net/metadata-only"
        for status, preference, final_url, expected in (
            (200, True, source, "|accessdate=2026-01-15"),
            (200, True, target, "|accessdate=2026-01-15"),
            (200, True, "https://EXAMPLE.org:443/a", "|accessdate=2026-01-15"),
            (200, True, source + "/", ""),
            (200, True, "http://example.org/a", ""),
            (200, True, other, ""),
            (403, True, source, ""),
            (200, False, source, ""),
        ):
            with self.subTest(
                status=status, preference=preference, final_url=final_url
            ):
                response = Response()
                response.status_code = status
                response.url = target
                response.raw = HTTPResponse(
                    body=BytesIO(b"<title>Source</title>"), preload_content=False
                )
                provider = Mock()

                def supply_url(citation):
                    citation.url = final_url

                provider.apply.side_effect = supply_url
                self.context.setPreferences({"addAccessDates": preference})
                with (
                    patch(
                        "refill.transforms.fillref.DefaultChain", [Download(), provider]
                    ),
                    patch(
                        "refill.dataparsers.download.session.get", return_value=response
                    ) as get,
                    patch("refill.transforms.fillref.date") as clock,
                ):
                    clock.today.return_value = date(2026, 1, 15)
                    result = self.apply(
                        FillRef(self.context), f"<ref>[{source} Example]</ref>"
                    )
                get.assert_called_once_with(source, stream=True)
                self.assertEqual(
                    Utils.unmarkWikicode(result),
                    f"<ref>{{{{Cite web|url={final_url}|title=Example{expected}"
                    + "}}</ref>",
                )

    def test_existing_access_date_survives_a_successful_fetch(self):
        url = "https://example.org/article"
        self.context.setPreferences({"addAccessDates": True})
        for field in ("accessdate", "access-date"):
            with self.subTest(field=field):
                response = Response()
                response.status_code = 200
                response.url = url
                response.raw = HTTPResponse(
                    body=BytesIO(b"<title>Source</title>"), preload_content=False
                )
                reference = (
                    "{{Cite web|url="
                    + url
                    + "|title=Example|"
                    + field
                    + "=2024-01-02}}"
                )
                with (
                    patch("refill.transforms.fillref.DefaultChain", [Download()]),
                    patch("refill.utils.session.get", return_value=response),
                ):
                    result = self.apply(
                        FillRef(self.context), f"<ref>{reference}</ref>"
                    )
                self.assertEqual(
                    Utils.unmarkWikicode(result),
                    "<ref>{{Cite web|url=" + url + "|title=Example"
                    "|accessdate=2024-01-02}}</ref>",
                )

    def test_citoid_metadata_after_403_does_not_create_access_date(self):
        url = "https://example.org/article"
        blocked = Response()
        blocked.status_code = 403
        blocked.raw = HTTPResponse(body=BytesIO(), preload_content=False)
        metadata = Response()
        metadata.status_code = 200
        metadata._content = json.dumps(
            [{"itemType": "webpage", "title": "News", "url": url}]
        ).encode()
        self.context.setPreferences({"addAccessDates": True})
        with patch.object(session, "get", side_effect=[blocked, metadata]) as get:
            result = self.apply(FillRef(self.context), f"<ref>{url}</ref>")
        self.assertEqual(get.call_count, 2)
        self.assertEqual(
            Utils.unmarkWikicode(result),
            "<ref>{{Cite web|url=https://example.org/article|title=News}}</ref>",
        )

    def test_ris_url_from_doi_alone_does_not_create_access_date(self):
        ris = Response()
        ris.status_code = 200
        ris._content = (
            b"TY  - JOUR\nTI  - Article\nUR  - https://example.org/paper\nER  -\n"
        )
        self.context.setPreferences({"addAccessDates": True})
        with patch.object(session, "get", return_value=ris) as get:
            result = self.apply(
                FillRef(self.context), "<ref>{{Cite journal|doi=10.1234/test}}</ref>"
            )
        get.assert_called_once_with(
            "https://doi.org/10.1234/test",
            headers={"Accept": "application/x-research-info-systems"},
        )
        self.assertEqual(
            Utils.unmarkWikicode(result),
            "<ref>{{Cite journal|url=https://example.org/paper|title=Article|doi=10.1234/test}}</ref>",
        )

    def test_pubmed_access_date_uses_the_original_url(self):
        url = "https://pubmed.ncbi.nlm.nih.gov/33400058/"
        source = Response()
        source.status_code = 200
        source.url = url
        source.raw = HTTPResponse(
            body=BytesIO(b"<title>Study</title>"), preload_content=False
        )
        metadata = Response()
        metadata.status_code = 200
        metadata._content = json.dumps(
            [{"itemType": "journalArticle", "title": "Study", "url": url.rstrip("/")}]
        ).encode()
        self.context.setPreferences({"addAccessDates": True})
        with (
            patch.object(session, "get", side_effect=[source, metadata]),
            patch("refill.transforms.fillref.date") as clock,
        ):
            clock.today.return_value = date(2026, 1, 15)
            result = self.apply(FillRef(self.context), f"<ref>{url}</ref>")
        self.assertEqual(
            Utils.unmarkWikicode(result),
            "<ref>{{Cite journal|url=https://pubmed.ncbi.nlm.nih.gov/33400058/"
            "|title=Study|accessdate=2026-01-15}}</ref>",
        )
