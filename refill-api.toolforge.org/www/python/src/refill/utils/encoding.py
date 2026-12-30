from codecs import lookup
from email.message import Message


def declared_charset(response):
    """Return a usable HTTP character set, or None for an invalid declaration."""
    content_type = response.headers.get("Content-Type")
    if not isinstance(content_type, str) or any(
        (ord(char) < 32 and char != "\t") or ord(char) == 127 for char in content_type
    ):
        return None

    header = Message()
    try:
        header["Content-Type"] = content_type
        charset = header.get_content_charset()
        if not charset:
            return None
        charset = charset.strip(" \t")
        if (
            not charset
            or not charset.isascii()
            or any(not (char.isalnum() or char in "-_.:+") for char in charset)
        ):
            return None

        # bytes.decode validates text codecs, excluding transforms such as rot13.
        # Multibyte codecs may reject the sample while still being valid codecs.
        try:
            b"x".decode(charset)
        except UnicodeError:
            pass
        return charset
    except (LookupError, ValueError, TypeError):
        # Treat an unusable declaration like an absent charset.
        return None


def decode_ris(response):
    # Requests assumes ISO-8859-1 for unlabeled text/*, including UTF-8 RIS.
    charset = declared_charset(response) or "utf-8"
    try:
        if lookup(charset).name == "utf-8":
            charset = "utf-8-sig"
        return response.content.decode(charset)
    except (LookupError, UnicodeError):
        return response.text
