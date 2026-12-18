"""Conservative evidence for archived source URL status."""

import re
from urllib.parse import urlsplit

from requests import Request, RequestException

from ..dataparsers.title import is_source_title


def same_url(first, second):
    def key(value):
        if not isinstance(value, str):
            return None
        try:
            url = urlsplit(value)
            if url.scheme not in {"http", "https"} or not url.hostname:
                return None
            if url.username is not None or url.password is not None:
                return None
            if url.port == 0:
                # Requests silently drops port zero during preparation.
                return None
            url = urlsplit(Request("GET", value).prepare().url)
            port = url.port
            if port is None:
                port = 443 if url.scheme == "https" else 80
            return url.scheme, url.hostname.lower(), port, url.path or "/", url.query
        except (ValueError, RequestException):
            return None

    left = key(first)
    return left is not None and left == key(second)


def usable_live_page(soup):
    if soup is None or soup.title is None:
        return False
    title = soup.title.get_text(" ", strip=True)
    if not is_source_title(title):
        return False
    # Citoid's existing blocklist also covers parked domains, login pages,
    # and known challenge titles. Match complete titles, not arbitrary words.
    from ..dataparsers.citoid import Citoid

    title = " ".join(title.casefold().split())
    if title in Citoid.BADDATA:
        return False
    status = (
        r"(?:http(?: error)?\s+)?(?:403|404|410|429|500|502|503|504)"
        r"(?:\s*[-:|–—]\s*.*|\s+(?:error|forbidden|(?:page )?not found|gone|"
        r"service unavailable|bad gateway|too many requests))?"
    )
    message = (
        r"(?:page (?:not found|unavailable|is unavailable|does not exist)|"
        r"(?:website|domain) (?:is )?for sale|domain (?:expired|parked|available)|"
        r"access denied|forbidden|service unavailable|temporarily unavailable|"
        r"internal server error|bad gateway|just a moment[.!…]*|"
        r"verify (?:that )?you are human|captcha|authentication required|"
        r"(?:sign in|log in|login)(?: required| to .+)?)"
    )
    # Match complete error messages on either side of site branding.
    parts = re.split(r"\s+[-|–—:]\s+", title)
    return not any(
        re.fullmatch(status, part) or re.fullmatch(message, part) for part in parts
    )
