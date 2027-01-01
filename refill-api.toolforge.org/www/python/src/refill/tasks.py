import os

from celery import Celery, states
from celery.exceptions import Ignore
from celery.utils.log import get_task_logger

from . import heartbeat  # noqa: F401 (registers the heartbeat signal handler)
from .models import Context
from .taskstatus import TrackedPageTask
from .transforms import FillExternal, FillRef, MergeRef
from .utils.useragent import PYWIKIBOT_USER_AGENT_FORMAT

os.environ.setdefault("PYWIKIBOT_NO_USER_CONFIG", "2")
os.environ.setdefault("CELERY_CONFIG_MODULE", "celeryconfig")

import mwparserfromhell  # noqa: E402,F401
import pywikibot  # noqa: E402
from pywikibot.exceptions import IsRedirectPageError  # noqa: E402

pywikibot.config.user_agent_format = PYWIKIBOT_USER_AGENT_FORMAT

logging = get_task_logger("refill2")
app = Celery("tasks")
app.config_from_envvar("CELERY_CONFIG_MODULE")


@app.task(bind=True, base=TrackedPageTask)
def fixWikipage(
    self,
    page: str,
    fam: str = "wikipedia",
    code: str = "en",
    wikicode: str = False,
    preferences: dict = {},
):
    site = pywikibot.Site(fam=fam, code=code)
    page = pywikibot.Page(site, page)

    source_revision = None
    if not wikicode:
        seen = set()
        while True:
            try:
                page.get()  # Load the page and check for redirects.
                # Use text and timestamp from the same cached revision object.
                source_revision = page.latest_revision
                wikicode = source_revision.text
                if not isinstance(wikicode, str):
                    raise ValueError("Source revision has no readable wikitext")
                break
            except IsRedirectPageError:
                title = page.title(with_section=False)
                if title in seen or len(seen) >= 10:
                    raise
                seen.add(title)
                target = page.getRedirectTarget(ignore_section=True)
                if target.site != site:
                    raise
                page = target

    ctx = Context()
    ctx.attachTask(self)
    ctx.attachPage(page, source_revision=source_revision)
    ctx.setPreferences(preferences)
    ctx.transforms = [MergeRef(ctx), FillRef(ctx), MergeRef(ctx), FillExternal(ctx)]
    try:
        ctx.applyTransforms(wikicode)
        return ctx.getResult()
    finally:
        ctx.executor.shutdown(wait=False, cancel_futures=True)


@app.task(bind=True, ignore_result=True)
def fail(self):
    self.update_state(state=states.FAILURE)
    raise Ignore()


@app.task(bind=True, ignore_result=True)
def revoke(self):
    self.update_state(state=states.REVOKED)
    raise Ignore()


TASK_MAPPING = {"fixWikipage": fixWikipage, "fail": fail, "revoke": revoke}

# Keep page content in the result backend and out of the Celery log line.
fixWikipage.resultrepr_maxsize = 1
