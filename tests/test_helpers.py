"""Unit tests of the shared rules (no database needed).   python -m pytest -q"""
from datetime import date
from decimal import Decimal

import pytest

from z3 import cursor, dates, ids, money
from z3.normalize import normalize_text, normalize_value_type
from z3.results import make_page


# --- normalization (assignment examples) ---
@pytest.mark.parametrize("raw, expected", [
    ("Alice\tSMITH", "alice smith"),
    ("Straße", "strasse"),
    ("  a  \n b  ", "a b"),          # NBSP and newline are whitespace
    ("x\x00y", "xy"),                     # U+0000 removed before NFKC
    ("ﬁle", "file"),                      # NFKC ligature
    ("\x00 \t", None),                    # empty result -> no value
    (None, None),
])
def test_normalize_text(raw, expected):
    assert normalize_text(raw) == expected


def test_normalize_value_type():
    assert normalize_value_type("  PERSON ") == "person"
    assert normalize_value_type("   ") is None


# --- ids ---
def test_source_id_order_is_numeric():
    a, b = ids.source_id("doc", 9), ids.source_id("doc", 10)
    assert a < b and a.encode() < b.encode()
    assert ids.parse_source_id(b, "doc") == ("doc", 10)


def test_source_id_keeps_64_bit_exact():
    big = 9223372036854775807
    assert ids.parse_source_id(ids.source_id("txn", big))[1] == big


@pytest.mark.parametrize("bad", [1.0, True, -1, "5"])
def test_source_id_rejects(bad):
    with pytest.raises(ids.InvalidId):
        ids.source_id("doc", bad)


def test_namespace_is_checked():
    with pytest.raises(ids.InvalidId):
        ids.parse_source_id(ids.source_id("event", 5), "doc")


def test_value_id_deterministic_and_typed():
    assert ids.value_id("person", "alice smith") == ids.value_id("person", "alice smith")
    assert ids.value_id("person", "paris") != ids.value_id("location", "paris")


def test_value_id_collision_is_detected():
    with pytest.raises(ValueError):
        ids.assign_value_ids([("person", "a"), ("person", "b")], hex_chars=0)


# --- dates ---
def test_document_date_classification():
    d = date(2005, 3, 15)
    assert dates.classify_document_date("3/15/2005", d, d, "day", "parsed") == (d, dates.USABLE)
    assert dates.classify_document_date(None, None, None, None, "missing") == (None, dates.MISSING)
    assert dates.classify_document_date("2005", date(2005, 1, 1), date(2005, 12, 31), "year", "parsed")[1] == dates.IMPRECISE
    assert dates.classify_document_date("??", None, None, None, "unparsed")[1] == dates.UNPARSEABLE
    late = date(2028, 1, 1)
    assert dates.classify_document_date("2028-01-01", late, late, "day", "parsed")[1] == dates.OUT_OF_WINDOW


def test_window_bounds_inclusive():
    assert dates.classify_iso_day(date(1900, 1, 1))[1] == dates.USABLE
    assert dates.classify_iso_day(date(2026, 12, 31))[1] == dates.USABLE
    assert dates.classify_iso_day(date(2027, 1, 1))[1] == dates.OUT_OF_WINDOW


def test_period_rules():
    assert dates.parse_period("2026-01-01", "2027-01-01") == (date(2026, 1, 1), date(2027, 1, 1))
    for args in [("2026-01-01", "2026-01-01"), ("2026-01-01", None), ("2026-1-1", "2027-01-01")]:
        with pytest.raises(dates.InvalidDate):
            dates.parse_period(*args)
    with pytest.raises(dates.InvalidDate):
        dates.parse_period("2026-01-01", "2026-02-02", max_days=31)
    with pytest.raises(dates.InvalidDate):
        dates.parse_period("2026-01-01", "2026-02-01", undated_only=True)


# --- money ---
def test_money():
    assert money.money_str(Decimal("12.3")) == "12.30"
    assert money.money_str(money.to_decimal128("-5")) == "-5.00"
    assert money.money_str(Decimal("-0.001")) == "0.00"
    assert money.money_str(None) is None
    with pytest.raises(TypeError):
        money.to_decimal128(1.5)


# --- cursor and page ---
def test_cursor_round_trip_and_binding():
    token = cursor.encode("v2", {"value_id": "val:1"}, "snap", {"d": "2005-01-01", "id": "doc:1"})
    assert cursor.decode(token, "v2", {"value_id": "val:1"}, "snap") == {"d": "2005-01-01", "id": "doc:1"}
    with pytest.raises(cursor.InvalidCursor):
        cursor.decode(token, "v2", {"value_id": "val:2"}, "snap")      # other filter
    with pytest.raises(cursor.InvalidCursor):
        cursor.decode("garbage!", "v2", {}, "snap")


def test_make_page():
    page = make_page([1, 2, 3], 2, lambda r: r, str)
    assert page == {"items": [1, 2], "has_more": True, "next_cursor": "2"}
    assert make_page([1], 2, lambda r: r, str) == {"items": [1], "has_more": False, "next_cursor": None}
