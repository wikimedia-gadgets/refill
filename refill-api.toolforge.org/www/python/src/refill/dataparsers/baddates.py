import string  # noqa: F401
from datetime import date, timedelta

from ..models import Citation
from ..models.publicationdate import earliest_date


class BadDates:
    def __init__(self):
        pass

    def apply(self, citation: Citation) -> Citation:
        if "date" in citation and not citation.isOriginal("date"):
            today = date.today()
            day = timedelta(days=1)
            if earliest_date(citation.date) > today + day:
                del citation.date

        return citation
