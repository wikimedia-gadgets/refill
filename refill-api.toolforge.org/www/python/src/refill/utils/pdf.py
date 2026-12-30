def is_pdf_type(value):
    """Match a PDF media type, allowing parameters and HTTP whitespace."""
    if not isinstance(value, str) or any(c in value for c in ("\r", "\n", "\x00")):
        return False
    return value.partition(";")[0].strip(" \t").lower() == "application/pdf"
