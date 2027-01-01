"""Conservative HTTP URL identity for download provenance."""

from urllib.parse import urlsplit

from requests import Request, RequestException


def url_identity(value):
    if not isinstance(value, str):
        return None
    try:
        original = urlsplit(value)
        if original.scheme not in {"http", "https"} or not original.hostname:
            return None
        if original.username is not None or original.password is not None:
            return None
        prepared = urlsplit(Request("GET", value).prepare().url)
        if original.port == 0:
            return None
        port = prepared.port
        if port is None:
            port = 443 if prepared.scheme == "https" else 80
        return (
            prepared.scheme,
            prepared.hostname,
            port,
            prepared.path or "/",
            prepared.query,
        )
    except (ValueError, RequestException, UnicodeError):
        return None


def same_download_url(first, second):
    left = url_identity(first)
    return left is not None and left == url_identity(second)
