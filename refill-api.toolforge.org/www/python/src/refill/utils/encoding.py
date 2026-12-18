from codecs import (
    BOM_UTF8,
    BOM_UTF16_BE,
    BOM_UTF16_LE,
    BOM_UTF32_BE,
    BOM_UTF32_LE,
    lookup,
)
from email.message import Message

LEGACY_CHARSETS = (
    {
        "ascii",
        "big5",
        "big5hkscs",
        "euc_jp",
        "euc_kr",
        "gb18030",
        "gb2312",
        "gbk",
        "iso2022_jp",
        "iso2022_kr",
        "koi8_r",
        "koi8_u",
        "mac_roman",
        "shift_jis",
        "shift_jis_2004",
    }
    | {f"cp{number}" for number in range(1250, 1259)}
    | {f"iso8859-{number}" for number in range(1, 17) if number != 12}
)
UNICODE_CHARSETS = {
    "utf-8",
    "utf-8-sig",
    "utf-16",
    "utf-16-le",
    "utf-16-be",
    "utf-32",
    "utf-32-le",
    "utf-32-be",
}


def declared_charset(response):
    header = Message()
    header["Content-Type"] = response.headers.get("Content-Type", "")
    return header.get_content_charset()


def decode_ris(response):
    # BOMs are explicit encoding evidence, not part of the first RIS tag.
    body = response.content
    if body.startswith((BOM_UTF32_LE, BOM_UTF32_BE)):
        charset = "utf-32"
    elif body.startswith((BOM_UTF16_LE, BOM_UTF16_BE)):
        charset = "utf-16"
    elif body.startswith(BOM_UTF8):
        charset = "utf-8-sig"
    else:
        charset = declared_charset(response) or "utf-8"
        try:
            charset = lookup(charset).name
            if charset not in LEGACY_CHARSETS and charset not in UNICODE_CHARSETS:
                return ""
            if charset == "utf-8":
                charset = "utf-8-sig"
        except LookupError:
            # An unknown label is not evidence of a particular legacy codec.
            charset = "utf-8-sig"
    try:
        text = body.decode(charset, errors="strict")
        text.encode("utf-8", errors="strict")
    except (LookupError, UnicodeError):
        # Do not fall back to Requests' lossy or ISO-8859-1 decoding.
        return ""
    if "\x00" in text or "\ufffd" in text:
        return ""
    return text
