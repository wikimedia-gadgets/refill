from refill.dataparsers import ParseURL
from refill.models import Citation


def parsed_citation(url):
    citation = Citation(url=url)
    ParseURL().apply(citation)
    return citation
