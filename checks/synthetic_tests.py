"""Synthetic tests, kept apart from the source snapshot and from the performance measurements.

The source has no event with an invalid interval, so K1 invalid_interval and the [from, to) boundaries
are checked on invented events; F1 / F2 money rules on invented transactions (zero, negative, missing,
rounding of half a cent, a group without any known amount). The documents are built with the same
build code (z3/build.py helpers) into a separate scratch database, which is dropped at the end.
Expected answers are written by hand below.

Run:  venv\\Scripts\\python.exe checks\\synthetic_tests.py
"""
import sys
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from z3 import build, ops, schema  # noqa: E402
from z3.config import mongo_client  # noqa: E402
from z3.ids import source_id  # noqa: E402
from z3.money import to_decimal128  # noqa: E402

SCRATCH = "z3_synthetic"
failures = []


def check(name, got, expected):
    ok = got == expected
    if not ok:
        failures.append(name)
    print(f"{'OK ' if ok else 'BAD'} {name}" + ("" if ok else f"\n      got      {got}\n      expected {expected}"))


def event(n, start, end):
    s, e = build.iso_date(start), build.iso_date(end)
    interval, end_exclusive = build.event_interval(s, e)
    return {"_id": source_id("event", n), "type": "synthetic", "track": "test", "headline": f"event {n}",
            "start": s, "end": e, "interval": interval, "end_exclusive": end_exclusive, "location": None,
            "narrative": None, "participants": [], "sources": []}


def txn(n, amount, day, category="cat"):
    d = build.iso_date(day)
    return {"_id": source_id("txn", n), "file_key": "SYN", "doc_id": None, "doc_ref_status": "not_found",
            "dataset": "SYN", "date": d, "month": d["value"].strftime("%Y-%m") if d["value"] else None,
            "amount": to_decimal128(None if amount is None else Decimal(amount)), "currency": "USD",
            "merchant": "m", "category": category}


def ids(answer, key):
    return [int(i[key].split(":")[1]) for i in answer["items"]]


def main():
    client = mongo_client()
    client.drop_database(SCRATCH)
    db = client[SCRATCH]
    try:
        schema.create_collections(db)                         # the same validators as the real model
        db.build_meta.insert_one({"_id": "current", "source_revision": "synthetic", "state": "done",
                                  "started_at": datetime.now(timezone.utc)})
        d = date
        db.events.insert_many([
            event(1, d(2010, 1, 10), d(2010, 1, 5)),          # end before start      -> invalid
            event(2, d(2010, 1, 10), d(2030, 1, 1)),          # end outside window    -> invalid
            event(3, d(2010, 1, 10), None),                   # one-day event         -> valid, ends 01-11
            event(4, d(2010, 1, 10), d(2010, 1, 10)),         # end = start           -> valid
            event(5, None, d(2010, 1, 12)),                   # no start              -> undated
            event(6, d(1899, 12, 31), None),                  # start outside window  -> undated
            event(7, d(2010, 1, 1), d(2010, 1, 31)),          # multi-day             -> valid
        ])
        k1 = lambda **a: ops.run(db, "k1", **a)               # noqa: E731
        check("K1 invalid_interval = end before start + end outside the window", ids(k1(mode="invalid_interval"), "event_id"), [1, 2])
        check("K1 undated = no start + start outside the window", ids(k1(mode="undated"), "event_id"), [5, 6])
        check("K1 [01-10, 01-11): order by start, then id", ids(k1(mode="range", date_from="2010-01-10", date_to="2010-01-11"), "event_id"), [7, 3, 4])
        check("K1 [01-11, 01-12): one-day events of 01-10 are out", ids(k1(mode="range", date_from="2010-01-11", date_to="2010-01-12"), "event_id"), [7])
        check("K1 [01-31, 02-01): last day of a multi-day event is in", ids(k1(mode="range", date_from="2010-01-31", date_to="2010-02-01"), "event_id"), [7])
        check("K1 [02-01, 02-08): after the end -> empty", ids(k1(mode="range", date_from="2010-02-01", date_to="2010-02-08"), "event_id"), [])
        check("K1 [01-03, 01-10): ends at the start of 01-10 events", ids(k1(mode="range", date_from="2010-01-03", date_to="2010-01-10"), "event_id"), [7])

        db.transactions.insert_many([
            txn(1, "0", d(2010, 1, 5)), txn(2, "-12.5", d(2010, 1, 5)), txn(3, None, d(2010, 1, 6)),
            txn(4, "0.005", d(2010, 1, 7)), txn(5, "-0.005", d(2010, 1, 7)),      # sum 0.000 -> "0.00", not "-0.00"
            txn(6, "-0.004", d(2010, 2, 1)),                                     # rounds to "0.00" ("-0.00" never)
            txn(7, None, d(2010, 3, 1)), txn(8, None, None),                     # groups without any known amount
            txn(9, "10.125", d(2010, 4, 1), category=None),                      # half away from zero: 10.13
        ])
        f1 = ops.run(db, "f1")
        check("F1 money as text with 2 places, missing stays null",
              [(int(i["txn_id"].split(":")[1]), i["amount"]) for i in f1["items"]],
              [(9, "10.13"), (7, None), (6, "0.00"), (4, "0.01"), (5, "-0.01"), (3, None), (1, "0.00"), (2, "-12.50"),
               (8, None)])
        f2 = ops.run(db, "f2")["groups"]
        check("F2 groups: count, known, missing, exact signed sum, null sum, null month and category last",
              [(g["month"], g["category"], g["count"], g["known_amounts"], g["missing_amounts"], g["sum"]) for g in f2],
              [("2010-01", "cat", 5, 4, 1, "-12.50"), ("2010-02", "cat", 1, 1, 0, "0.00"),
               ("2010-03", "cat", 1, 0, 1, None), ("2010-04", None, 1, 1, 0, "10.13"), (None, "cat", 1, 0, 1, None)])
        check("F2 undated_only = the unknown month group", [(g["month"], g["count"]) for g in ops.run(db, "f2", undated_only=True)["groups"]],
              [(None, 1)])
    finally:
        client.drop_database(SCRATCH)
    print("RESULT:", "all synthetic tests passed" if not failures else f"{len(failures)} failed")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
