from furl import furl

from ..models import Citation
from ..utils import HomepageRedirectError


class DetectDeadLink:
    def __init__(self):
        pass

    def apply(self, citation: Citation) -> Citation:
        if (
            "url" not in citation
            or "parsedUrl" not in citation.raw
            or "downloaded" not in citation.raw
        ):
            return citation

        if citation.url in citation.raw.get("pdf_urls", ()):
            return citation

        origUrl = citation.raw["parsedUrl"]
        finalUrl = furl(citation.raw["downloaded"].url)

        home_paths = {"", "index.html", "index.htm", "index.php"}
        origin_is_home = (
            str(origUrl.path).strip("/") in home_paths and not origUrl.query
        )
        destination_is_home = (
            str(finalUrl.path).strip("/") in home_paths and not finalUrl.query
        )
        if not origin_is_home and destination_is_home:
            raise HomepageRedirectError(citation.url)

        return citation
