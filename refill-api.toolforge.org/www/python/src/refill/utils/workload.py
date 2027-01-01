"""Application limits for submitted and retrieved wikitext."""

from itertools import chain, islice

MAX_WIKITEXT_BYTES = 2 * 1024 * 1024
MAX_REQUEST_BYTES = 4 * 1024 * 1024
MAX_WORK_ITEMS = 2000


class WorkloadLimitError(ValueError):
    pass


def check_text_size(wikitext):
    if len(wikitext.encode("utf-8")) > MAX_WIKITEXT_BYTES:
        raise WorkloadLimitError("Wikitext exceeds the 2 MiB limit")


def check_work_items(wikicode):
    references = (
        tag for tag in wikicode.ifilter_tags() if str(tag.tag).lower() == "ref"
    )
    links = (
        link
        for link in wikicode.ifilter_external_links(recursive=False)
        if not link.title
    )
    if (
        sum(1 for _ in islice(chain(references, links), MAX_WORK_ITEMS + 1))
        > MAX_WORK_ITEMS
    ):
        raise WorkloadLimitError(
            f"Page has more than {MAX_WORK_ITEMS} references and bare links"
        )
