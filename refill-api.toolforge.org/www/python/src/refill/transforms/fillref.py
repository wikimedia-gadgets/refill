import re
import time
import traceback
from concurrent.futures import TimeoutError as FuturesTimeoutError
from concurrent.futures import as_completed
from datetime import date

from ..dataparsers import DefaultChain
from ..dataparsers.enrichment import enrich_reference
from ..formatters import CiteTemplate
from ..utils import NoTitleError, Parser, Utils
from ..utils.archivepolicy import (
    DeprecatedArchiveError,
    reference_has_deprecated_archive,
)
from ..utils.errors import MissingArchiveDateError
from .transform import Transform

# Upper bound for fetching every reference of a page
FILL_TIMEOUT_SECONDS = 180
LINKROT_TEMPLATES = {
    "bare",
    "bare links",
    "barelinks",
    "bare url",
    "bare references",
    "bare refs",
    "bare urls",
    "cleanup link rot",
    "cleanup link-rot",
    "cleanup-link-rot",
    "cleanup-linkrot",
    "link rot",
    "linkrot",
    "cleanup-bare urls",
}


class FillRef(Transform):
    def __init__(self, ctx=None):
        super().__init__(ctx)
        self.formatter = CiteTemplate(ctx=ctx)
        self.changed_count = 0

    def apply(self, wikicode):
        tags = wikicode.filter_tags()

        futures = {}

        refCount = 0
        completeCount = 0
        processedCount = 0
        errored = False

        self._ctx.reportProgress("SCANNING", 0, {})
        for tag in tags:
            if str(tag.tag).lower() != "ref" or tag.self_closing or not tag.contents:
                continue

            if "Retrieved" in tag.contents:
                # Do not touch such citations
                continue

            try:
                citation = Parser.parse(tag.contents)
            except (TypeError, ValueError) as error:
                self._record_error(tag, error)
                refCount += 1
                processedCount += 1
                errored = True
                continue
            if not citation:
                continue

            # Only flag refs that reFill would otherwise fill. Complete citations that it skips are left alone silently, so they don't add errors or keep cleanup templates like {{Bare URLs}} on the page.
            if reference_has_deprecated_archive(tag.contents):
                self._record_error(tag, DeprecatedArchiveError())
                errored = True
                continue

            refCount += 1

            futures[self._ctx.executor.submit(self._fulfill, citation)] = tag

        if processedCount:
            self._reportFetchProgress(processedCount, refCount, completeCount)

        deadline = time.monotonic() + FILL_TIMEOUT_SECONDS
        try:
            for future in as_completed(
                futures, timeout=max(0, deadline - time.monotonic())
            ):
                tag = futures.pop(future)
                changed = self._collect(future, tag)
                completeCount += changed
                errored |= not changed
                processedCount += 1
                self._reportFetchProgress(processedCount, refCount, completeCount)
        except FuturesTimeoutError:
            for future, tag in futures.items():
                if future.done():
                    changed = self._collect(future, tag)
                    completeCount += changed
                    errored |= not changed
                else:
                    future.cancel()
                    self._record_error(tag, TimeoutError("Citation fetch timed out"))
                    errored = True
                processedCount += 1
                self._reportFetchProgress(processedCount, refCount, completeCount)

        self.changed_count = completeCount if not errored else 0

        return wikicode

    def finalize(self, wikicode):
        if self._ctx.errors or not (
            self.changed_count
            or any(
                getattr(transform, "changed_count", 0)
                for transform in self._ctx.transforms
            )
        ):
            return

        resolved_links = set()
        for template in wikicode.ifilter_templates():
            if not self._has_citation_title(template):
                continue
            # Only direct URL values in recognized locator parameters qualify.
            # Do not exempt nested templates or arbitrary parameters.
            locators = set()
            for param in template.params:
                name = str(param.name).strip().lower().replace("_", "-")
                if name in {
                    "url",
                    "archive-url",
                    "archiveurl",
                    "chapter-url",
                    "chapterurl",
                }:
                    locator = name.replace("-", "")
                    if locator in locators:
                        # Duplicate parameters may mask an unresolved URL.
                        return
                    locators.add(locator)
                    value = param.value
                    links = value.filter_external_links(recursive=False)
                    if len(links) == 1 and str(value).strip() == str(links[0]):
                        resolved_links.add(id(links[0]))
        for link in wikicode.ifilter_external_links():
            if link.title and link.title.strip_code().strip():
                continue
            if id(link) not in resolved_links:
                return

        for tag in wikicode.ifilter_tags():
            if str(tag.tag).lower() != "ref" or tag.self_closing or not tag.contents:
                continue
            if self._has_unresolved_locator(tag.contents):
                return
        for template in wikicode.filter_templates(recursive=False):
            if (
                str(template.name).strip().lower().replace("_", " ")
                in LINKROT_TEMPLATES
            ):
                wikicode.remove(template)

    @staticmethod
    def _is_citation_template(template):
        name = " ".join(str(template.name).strip().lower().replace("_", " ").split())
        name = name.removeprefix("template:").strip()
        return name in {
            "citation",
            "cite web",
            "cite news",
            "cite journal",
            "cite book",
            "cite magazine",
            "cite report",
            "cite thesis",
            "cite conference",
            "cite encyclopedia",
            "cite press release",
            "cite arxiv",
            "cite document",
        }

    @classmethod
    def _has_citation_title(cls, template):
        return cls._is_citation_template(template) and any(
            template.has(field, ignore_empty=True)
            and template.get(field).value.strip_code().strip()
            for field in ("title", "script-title")
        )

    @classmethod
    def _has_unresolved_locator(cls, contents):
        from mwparserfromhell.nodes import Comment, Template

        # Only identifier-shaped plain text, not identifiers in ordinary prose.
        nodes = [
            node
            for node in contents.nodes
            if not isinstance(node, Comment) and str(node).strip()
        ]
        if nodes and all(
            isinstance(node, Template)
            and str(node.name).strip().lower().removeprefix("template:").strip()
            in {"doi", "pmid", "pmc", "arxiv"}
            for node in nodes
        ):
            return True
        plain = Utils.unmarkWikicode(" ".join(map(str, nodes))).strip()
        if re.fullmatch(
            r"(?:doi\s*:?\s*10\.\d+/\S+|10\.\d+/\S+|"
            r"pmid\s*:?\s*\d+|pmc\s*:?\s*\d+|"
            r"arxiv\s*:?\s*[^\s]+)",
            plain,
            re.IGNORECASE,
        ):
            return True
        for template in contents.ifilter_templates():
            if cls._has_citation_title(template):
                continue
            if template.has("url", ignore_empty=True) or (
                cls._is_citation_template(template)
                and any(
                    template.has(field, ignore_empty=True)
                    for field in ("doi", "pmid", "pmc", "arxiv")
                )
            ):
                return True
        return False

    def _reportFetchProgress(self, processedCount, refCount, completeCount):
        self._ctx.reportProgress(
            "FETCHING",
            processedCount / refCount,
            {
                "count": completeCount,
            },
        )

    def _collect(self, future, tag):
        try:
            result = future.result()
            if not result["successful"]:
                self._record_error(tag, result["error"])
                return 0
            citation = result["citation"]
            new = str(self.formatter.format(citation))
        except Exception as error:
            self._record_error(tag, error)
            return 0

        changeId = self._ctx.reportChange(
            {"old": str(tag.contents), "new": new, "meta": {"type": citation.type}}
        )
        tag.contents = f"RFLc{changeId}LFR{new}"
        return 1

    def _record_error(self, tag, error):
        self._ctx.logging.debug(
            "Reference %s at %s",
            type(error).__name__,
            "".join(traceback.format_tb(error.__traceback__)),
        )
        errorId = self._ctx.reportError({"type": type(error).__name__})
        tag.contents = f"RFLe{errorId}LFR{tag.contents}"

    def _fulfill(self, citation):
        url = citation.url
        err = None

        citation.freezeOriginal()

        try:
            citation = enrich_reference(citation, DefaultChain)
        except Exception as error:
            err = error

        if (
            err is None
            and "title" in citation
            and citation.isLocatable()
            and "archiveurl" in citation
            and "archivedate" not in citation
        ):
            err = MissingArchiveDateError(citation.url)

        if err:
            return {
                "successful": False,
                "error": err,
            }
        elif "title" in citation and (
            "url" in citation
            or (
                self.formatter.template_name(citation) in {"Cite journal", "Cite book"}
                and citation.isLocatable()
            )
        ):
            if self._ctx.getPreference("addAccessDates", False):
                citation.accessdate = date.today()

            return {"successful": True, "citation": citation}
        else:
            return {
                "successful": False,
                "error": NoTitleError(url),
            }
