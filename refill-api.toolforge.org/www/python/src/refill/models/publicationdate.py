"""Parse bibliographic dates without guessing missing components."""

import re
from datetime import date

from dateparser.date import DateDataParser

MONTHS = (
    "January February March April May June July August September October "
    "November December"
).split()
MONTH_NUMBERS = {
    name.casefold(): index
    for index, month in enumerate(MONTHS, 1)
    for name in (month, month[:3])
}


def parse_date(value, *, allow_partial=False):
    value = value.strip()
    year = re.fullmatch(r"[0-9]{4}", value)
    numeric = re.fullmatch(r"([0-9]{4})-([0-9]{2})", value)
    named = re.fullmatch(r"([A-Za-z]+)\.? +([0-9]{4})", value)
    partial = None
    if year:
        date(int(value), 1, 1)
        partial = value
    elif numeric:
        y, m = map(int, numeric.groups())
        date(y, m, 1)
        partial = "{:04d}-{:02d}".format(y, m)
    elif named and named[1].casefold() in MONTH_NUMBERS:
        y, m = int(named[2]), MONTH_NUMBERS[named[1].casefold()]
        date(y, m, 1)
        partial = "{:04d}-{:02d}".format(y, m)
    if partial is not None:
        if allow_partial:
            return partial
        raise ValueError(f"Incomplete date {value}")
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return date.fromisoformat(value)
    # dateparser 1.5.1 exposes which components were actually supplied.
    # Do not use its filled-in defaults to manufacture a publication date.
    parsed = DateDataParser(
        settings={"PARSERS": ["absolute-time"], "REQUIRE_PARTS": ["year"]}
    ).get_date_data(value)
    if parsed.date_obj is None:
        raise ValueError(f"Invalid or incomplete date {value}")
    parts = set(parsed.parts)
    if {"year", "month", "day"} <= parts:
        return parsed.date_obj.date()
    if allow_partial and parts == {"year", "month"}:
        return "{:04d}-{:02d}".format(parsed.date_obj.year, parsed.date_obj.month)
    if allow_partial and parts == {"year"}:
        return "{:04d}".format(parsed.date_obj.year)
    raise ValueError(f"Incomplete date {value}")


def earliest_date(value):
    if isinstance(value, date):
        return value
    parts = [int(part) for part in value.split("-")]
    return date(parts[0], parts[1] if len(parts) == 2 else 1, 1)
