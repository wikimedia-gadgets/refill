import time
import traceback
from concurrent.futures import TimeoutError as FuturesTimeoutError
from concurrent.futures import as_completed
from datetime import date

from ..dataparsers import DefaultChain
from ..dataparsers.enrichment import enrich_reference
from ..formatters import CiteTemplate
from ..utils import NoTitleError, Parser
from ..utils.archivepolicy import (
    DeprecatedArchiveError,
    reference_has_deprecated_archive,
)
from ..utils.errors import MissingArchiveDateError, MissingPdfTitleError
from .transform import Transform

# Upper bound for fetching every reference of a page
FILL_TIMEOUT_SECONDS = 180


class FillRef(Transform):
    def __init__(self, ctx=None):
        super().__init__(ctx)
        self.formatter = CiteTemplate(ctx=ctx)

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

        if not errored:
            linkrot_templates = [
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
            ]
            for template in wikicode.ifilter_templates():
                if template.name.lower() in linkrot_templates:
                    wikicode.remove(template)

        return wikicode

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
        original_title = citation.title
        err = None

        citation.freezeOriginal()

        try:
            citation = enrich_reference(citation, DefaultChain)
        except Exception as error:
            err = error

        # Optional providers may return a copied citation. Inspect the final
        # citation, and only trust PDF evidence associated with its source URL.
        is_pdf = "url" in citation and citation.url in citation.raw.get("pdf_urls", ())
        if err is None and is_pdf and original_title:
            citation.title = original_title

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
            error_type = MissingPdfTitleError if is_pdf else NoTitleError
            return {
                "successful": False,
                "error": error_type(url),
            }
