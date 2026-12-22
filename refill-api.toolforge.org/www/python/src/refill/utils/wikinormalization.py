"""MediaWiki NFC policy for generated human-readable display text."""

import re
from unicodedata import normalize

# Start the email check at @ so long words are scanned only once.
OPAQUE_TEXT = re.compile(
    r"\[\[|\{\{|<[/!?a-z]|(?:https?|ftp)://|(?<!\S)//[^\s/]|"
    r"\b(?:doi:|10\.\d{1,9}/)|(?<=[^\s@])@[^\s@]+\.[^\s@]+",
    re.IGNORECASE,
)


def normalize_display_text(value):
    # Preserve embedded wiki markup and literal locators for manual review.
    if OPAQUE_TEXT.search(value):
        return value
    return normalize("NFC", value)
