from concurrent.futures import TimeoutError as FuturesTimeoutError
from concurrent.futures import as_completed

from celery.exceptions import SoftTimeLimitExceeded

from ..dataparsers import DefaultChain
from ..models import Citation
from .fillref import FILL_TIMEOUT_SECONDS
from .transform import Transform


class FillExternal(Transform):
    def __init__(self, ctx=None):
        super().__init__(ctx)

    def apply(self, wikicode):
        self._ctx.reportProgress("SCANNING", 0, {})
        pending = {
            self._ctx.executor.submit(self._fulfill, str(link.url)): link
            for link in wikicode.ifilter_external_links(recursive=False)
            if not link.title
        }
        total = len(pending)
        try:
            for future in as_completed(pending, timeout=FILL_TIMEOUT_SECONDS):
                self._collect(future, pending.pop(future))
                self._ctx.reportProgress("FETCHING", (total - len(pending)) / total, {})
        except FuturesTimeoutError:
            for future, link in pending.items():
                if future.done():
                    self._collect(future, link)
                else:
                    future.cancel()
                    self._ctx.reportError({"type": "TimeoutError"})
            self._ctx.reportProgress("FETCHING", 1, {})

        return wikicode

    def _collect(self, future, link):
        try:
            title = future.result()
        except SoftTimeLimitExceeded:
            raise
        except Exception as error:
            self._ctx.reportError({"type": type(error).__name__})
        else:
            if title:
                link.title = title
                link.brackets = True

    def _fulfill(self, url):
        citation = Citation(url=url)
        citation.freezeOriginal()
        for parser in DefaultChain:
            parser.apply(citation)
        return citation.title
