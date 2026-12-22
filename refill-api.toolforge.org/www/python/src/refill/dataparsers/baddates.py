import string  # noqa: F401
from datetime import date, timedelta

from ..models import Citation


class BadDates:
    def __init__(self):
        pass

    def apply(self, citation: Citation) -> Citation:
        cutoff = date.today() + timedelta(days=1)
        if "date" in citation and not citation.isOriginal("date"):
            value = citation.date
            if isinstance(value, str):
                parts = [int(part) for part in value.split("-")]
                value = date(parts[0], parts[1] if len(parts) == 2 else 1, 1)
            if value > cutoff:
                del citation.date

        if "year" in citation and citation.isOriginal("year"):
            if "date" in citation and not citation.isOriginal("date"):
                del citation.date
        elif "year" in citation:
            if not 1 <= citation.year <= cutoff.year or "date" in citation:
                # A publication date already includes its year. Do not emit
                # redundant or conflicting derived year metadata.
                del citation.year
        return citation
