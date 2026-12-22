"""Validation for externally supplied citation metadata."""


def valid_unicode_text(value):
    if not isinstance(value, str) or "\ufffd" in value or "\x00" in value:
        return False
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeEncodeError:
        return False
    return True
