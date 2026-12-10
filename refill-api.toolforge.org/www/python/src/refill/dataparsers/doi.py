from urllib.parse import quote

from ..models import Citation
from ..utils import session
from ..utils.encoding import decode_ris


class DOI:
    def __init__(self):
        pass

    def apply(self, citation: Citation) -> Citation:
        if "doi" not in citation or citation.isDerived("doi"):
            # Do not proceed if DOI is parsed by another dataparser
            return citation

        # DOI names are not URLs: encode the literal UTF-8 identifier.
        prefix, separator, suffix = citation.doi.partition("/")
        if not separator or not suffix:
            return citation
        doiUrl = (
            "https://doi.org/" + quote(prefix, safe="") + "/" + quote(suffix, safe="")
        )
        # Avoid URL dot-segment normalization for a suffix of '.' or '..'.
        if suffix in {".", ".."}:
            doiUrl = "https://doi.org/" + quote(prefix, safe="") + "%2F" + suffix
        response = session.get(
            doiUrl,
            headers={
                "Accept": "application/x-research-info-systems",
            },
        )

        if response.status_code != 200:
            return citation

        citation.raw["ris"] = decode_ris(response)

        return citation
