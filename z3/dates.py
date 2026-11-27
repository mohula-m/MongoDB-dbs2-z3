"""Dates of Z3, section 4 'Dátumy a filtre'.

The raw text is parsed only once, by the deterministic parser of Z1 (scripts/import_z1.py,
rule R-date). Z3 reads the stored Z1 result and maps it to the Z3 status with the functions
below, so MongoDB and the SQL checks work with the same parse result.

BSON has no date-only type: a day is stored as a datetime at 00:00 UTC.
"""
from datetime import date, datetime, timedelta, timezone

WINDOW_FIRST = date(1900, 1, 1)
WINDOW_LAST = date(2026, 12, 31)          # inclusive

USABLE = "usable"
MISSING = "missing"
IMPRECISE = "imprecise"
UNPARSEABLE = "unparseable"
OUT_OF_WINDOW = "out_of_window"
STATUSES = (USABLE, MISSING, IMPRECISE, UNPARSEABLE, OUT_OF_WINDOW)


class InvalidDate(ValueError):
    pass


def in_window(day):
    return WINDOW_FIRST <= day <= WINDOW_LAST


def classify_document_date(raw, date_from, date_to, precision, z1_status):
    """Z1 document date (z1.document: date_raw, date_from, date_to, date_precision, date_status)
    -> (usable day or None, Z3 status).

    Known limit (document it in the report): the Z1 parser accepts years 1900-2030 and returns
    'unparsed' for anything outside, so a day before 1900 ends up 'unparseable', not 'out_of_window'.
    Days 2027-2030 were parsed by Z1 and become 'out_of_window' here.
    """
    if raw is None or z1_status == "missing":
        return None, MISSING
    if z1_status != "parsed":
        return None, UNPARSEABLE
    if precision != "day" or date_from != date_to:
        return None, IMPRECISE          # year / month / range: the day is never guessed
    if not in_window(date_from):
        return None, OUT_OF_WINDOW
    return date_from, USABLE


def classify_iso_day(day):
    """Event / transaction dates: Z1 accepted only ISO days (rule R-isodate) -> (day or None, status)."""
    if day is None:
        return None, MISSING
    if not in_window(day):
        return None, OUT_OF_WINDOW
    return day, USABLE


def to_bson(day):
    """date -> datetime at 00:00 UTC (how a day is stored in MongoDB)."""
    return None if day is None else datetime(day.year, day.month, day.day, tzinfo=timezone.utc)


def from_bson(value):
    return None if value is None else value.date()


def parse_day(text, name):
    """Exact day 'YYYY-MM-DD' from user input; anything else is invalid input."""
    try:
        if len(text) != 10:
            raise ValueError
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        raise InvalidDate(f"{name} must be an exact day YYYY-MM-DD, got {text!r}")


def parse_period(date_from, date_to, undated_only=False, max_days=None):
    """Validates the common filter [from, to). Returns (from, to) as days, or (None, None).
    undated_only cannot be combined with a period; both bounds are needed and from < to."""
    if date_from is None and date_to is None:
        return None, None
    if undated_only:
        raise InvalidDate("undated_only cannot be combined with a period")
    if date_from is None or date_to is None:
        raise InvalidDate("a period needs both 'from' and 'to'")
    first, end = parse_day(date_from, "from"), parse_day(date_to, "to")
    if not first < end:
        raise InvalidDate("the period must satisfy from < to")
    if max_days is not None and end - first > timedelta(days=max_days):
        raise InvalidDate(f"the period may be at most {max_days} days long")
    return first, end
