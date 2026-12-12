from requests import RequestException

from . import (
    DOI,
    JSTOR,
    NCBI,
    RIS,
    ArchiveIs,
    ArXiv,
    BadAuthors,
    BadDates,
    Citoid,
    ParseSpecial,
    Title,
)

OPTIONAL_PARSERS = (
    Title,
    ArchiveIs,
    Citoid,
    BadAuthors,
    BadDates,
    ParseSpecial,
    DOI,
    NCBI,
    JSTOR,
    RIS,
    ArXiv,
)


def enrich_reference(citation, parsers):
    for parser in parsers:
        if not isinstance(parser, OPTIONAL_PARSERS):
            parser.apply(citation)
            continue

        candidate = citation.copy_for_enrichment()
        try:
            parser.apply(candidate)
        except (RequestException, ValueError):
            continue
        citation = candidate

    return citation
