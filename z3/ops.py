"""The ten required operations, run as a script (no web application, no API).

    python -m z3.ops d1 --dataset DataSet9 --from 2005-01-01 --to 2006-01-01
    python -m z3.ops d2 doc:00000000000000012345
    python -m z3.ops v2 val:9f3a0c1d2e4b5a67 --cursor <next_cursor of the previous page>
    python -m z3.ops text doc:00000000000000012345        (full original text, from D2)

Prints the answer as JSON. Every answer is read only from MongoDB (model: docs/checkpoint.md).

Paging: every list reads limit + 1 items in the exact answer order from an index and continues
"strictly after" the sort key of the last item (keyset). The cursor holds that key and a fingerprint
of the operation, filters and build snapshot (z3/cursor.py).
"""
import argparse
import json
import sys
from datetime import date, datetime

from bson.decimal128 import Decimal128

from z3 import cursor as cursors
from z3.config import mongo_db
from z3.cursor import InvalidCursor
from z3.dates import InvalidDate, from_bson, parse_period, to_bson
from z3.ids import InvalidId, parse_source_id
from z3.money import money_str
from z3.normalize import SUPPORTED_VALUE_TYPES, normalize_text, normalize_value_type
from z3.results import NOT_FOUND, InvalidInput, make_page

PAGE = 20           # D1, D2 events, V1, V2, K1, K2 lists, F1
CHUNK_PAGE = 10     # D3
PREVIEW_VALUES = 10  # D2
K1_MAX_DAYS = 31


# ======================================================================= shared helpers
def _snapshot(db):
    """The build the answer comes from; a cursor of another build is refused."""
    meta = db.build_meta.find_one({"_id": "current"}, {"source_revision": 1, "started_at": 1, "state": 1})
    if meta is None or meta["state"] != "done":
        raise InvalidInput("the MongoDB model is not built (run python -m z3.build)")
    return f"{meta['source_revision']}@{meta['started_at'].isoformat()}"


def _day(value):
    """BSON date -> 'YYYY-MM-DD' (or None)."""
    return None if value is None else from_bson(value).isoformat()


def _check_id(logical_id, namespace):
    parse_source_id(logical_id, namespace)         # raises InvalidId -> error answer
    return logical_id


def _check_value_id(value_id):
    if not isinstance(value_id, str) or not value_id.startswith("val:") or len(value_id) < 20 or \
            any(c not in "0123456789abcdef" for c in value_id[4:]):
        raise InvalidInput(f"not a value id: {value_id!r}")
    return value_id


def _text_filter(value, name):
    """Exact filter (dataset, currency, category, event type): compared as written in the source."""
    if value is not None and value == "":
        raise InvalidInput(f"{name} must not be empty")
    return value


def _period_filter(field, date_from, date_to, undated_only):
    """[from, to) on a usable day; undated_only = no usable day. -> (filter dict, params for the cursor)."""
    first, end = parse_period(date_from, date_to, undated_only)
    if undated_only:
        return {field: None}, {"undated_only": True}
    if first is None:
        return {}, {}
    return {field: {"$gte": to_bson(first), "$lt": to_bson(end)}}, {"from": first.isoformat(),
                                                                     "to": end.isoformat()}


def _after_date_desc(date_field, id_field, position):
    """Keyset for the order 'date desc, undated (null) last, id asc', strictly after (day, id).
    MongoDB sorts null below every date, so in a descending order the undated items come last."""
    day, last_id = position
    if day is None:
        return {date_field: None, id_field: {"$gt": last_id}}
    d = to_bson(date.fromisoformat(day))
    return {"$or": [{date_field: {"$lt": d}}, {date_field: d, id_field: {"$gt": last_id}}, {date_field: None}]}


def _list(collection, op, params, snapshot, cursor, query, after, sort, limit, position_of, item,
          projection=None):
    """One keyset page, shared by all list operations (D1, D3, V1, V2, K1, F1, the D2 / K2 sub-lists).

    collection, query, sort, projection - what to read and in which order (the order of an index)
    op, params, snapshot               - what the cursor belongs to; a cursor of another one is refused
    cursor                             - None for the first page, else the token of the previous page
    after(position)      -> filter "strictly after this position" (keyset condition)
    position_of(row)     -> the position of a row, e.g. (date, doc_id); stored in the next cursor
    item(row)            -> the row as the answer shows it
    limit                - page size; limit + 1 rows are read, the extra one only says has_more
    """
    position = cursors.decode(cursor, op, params, snapshot)
    if position is not None:
        query = {"$and": [query, after(position)]} if query else after(position)
    rows = list(collection.find(query, projection).sort(sort).limit(limit + 1))
    page = make_page(rows, limit, position_of,
                     lambda pos: cursors.encode(op, params, snapshot, pos))
    page["items"] = [item(r) for r in page["items"]]
    return page


def _card(doc_id, file_key, dataset, doc_type, day, status):
    """The D1 card (D1, D2 and V2 return the same fields)."""
    return {"doc_id": doc_id, "file_key": file_key, "dataset": dataset,
            "doc_type_raw": doc_type["raw"], "doc_type": doc_type["norm"],
            "date": _day(day), "date_status": status}


def _value(v):
    return {"value_id": v["value_id"], "type": v["type"], "text": v["text"], "mentions": v["mentions"]}


def _exists(collection, _id):
    return collection.count_documents({"_id": _id}, limit=1) == 1


# ======================================================================= D: documents
def d1_documents(db, dataset=None, doc_type=None, date_from=None, date_to=None, undated_only=False, cursor=None):
    """D1: document list. Order: usable date desc, undated last, doc id asc. 20 per page, keyset.
    Index: d1 / d1_dataset / d1_type / d1_dataset_type (filters + date.value desc + _id)."""
    query, params = _period_filter("date.value", date_from, date_to, undated_only)
    if _text_filter(dataset, "dataset") is not None:
        query["dataset"] = params["dataset"] = dataset
    if doc_type is not None:
        norm = normalize_text(doc_type)            # the same rule as the stored doc_type.norm
        if norm is None:
            raise InvalidInput("doc_type is empty after normalization")
        query["doc_type.norm"] = params["doc_type"] = norm
    return _list(db.documents, "d1", params, _snapshot(db), cursor, query,
                 lambda pos: _after_date_desc("date.value", "_id", pos),
                 [("date.value", -1), ("_id", 1)], PAGE,
                 lambda r: (_day(r["date"]["value"]), r["_id"]),
                 lambda r: _card(r["_id"], r["file_key"], r["dataset"], r["doc_type"],
                                 r["date"]["value"], r["date"]["status"]),
                 {"file_key": 1, "dataset": 1, "doc_type": 1, "date.value": 1, "date.status": 1})


def _d2_events(db, doc_id, snapshot, cursor):
    """Related events of a document: distinct event ids asc, through the multikey index d2_events.
    An event with several sources pointing to this document is still one event document -> once."""
    return _list(db.events, "d2_events", {"doc_id": doc_id}, snapshot, cursor, {"sources.doc_id": doc_id},
                 lambda last_id: {"_id": {"$gt": last_id}}, [("_id", 1)], PAGE,
                 lambda r: r["_id"], lambda r: {"event_id": r["_id"], "headline": r["headline"]},
                 {"headline": 1})


def d2_document_detail(db, doc_id, events_cursor=None):
    """D2: card + raw date + 500-code-point preview + top 10 values + one page of related events.
    Reads one document card (with its precomputed top 10) and at most 21 small event documents."""
    _check_id(doc_id, "doc")
    snapshot = _snapshot(db)
    d = db.documents.find_one({"_id": doc_id}, {
        "file_key": 1, "dataset": 1, "doc_type": 1, "date": 1, "preview": 1, "has_more_text": 1,
        "text_chars": 1, "top_values": 1, "top_values_has_more": 1})
    if d is None:
        return NOT_FOUND
    top = d["top_values"]
    # the preview is the first page of V1 (same order), so V1 continues after its 10th value
    v1_cursor = (cursors.encode("v1", {"doc_id": doc_id}, snapshot, (top[-1]["mentions"], top[-1]["value_id"]))
                 if d["top_values_has_more"] else None)
    return {
        "status": "ok",
        **_card(doc_id, d["file_key"], d["dataset"], d["doc_type"], d["date"]["value"], d["date"]["status"]),
        "date_raw": d["date"]["raw"],
        "preview": d["preview"], "has_more_text": d["has_more_text"], "text_chars": d["text_chars"],
        "values": {"items": [_value(v) for v in top], "has_more": d["top_values_has_more"],
                   "next_cursor": v1_cursor},
        "events": _d2_events(db, doc_id, snapshot, events_cursor),
        "links": {"full_text": f"python -m z3.ops text {doc_id}",
                  "chunks": f"python -m z3.ops d3 {doc_id}",
                  "transactions": f"python -m z3.ops f1 --doc-id {doc_id}"},
    }


def full_text(db, doc_id):
    """Whole original text of a document (from D2), joined from its doc_texts parts in order."""
    _check_id(doc_id, "doc")
    d = db.documents.find_one({"_id": doc_id}, {"text_parts": 1, "text_chars": 1})
    if d is None:
        return NOT_FOUND
    parts = [p["text"] for p in db.doc_texts.find({"doc_id": doc_id}, {"text": 1}).sort("part", 1)]
    text = "".join(parts)
    if len(parts) != d["text_parts"] or len(text) != d["text_chars"]:
        raise RuntimeError(f"text of {doc_id} is incomplete in MongoDB")      # never cut silently
    return {"status": "ok", "doc_id": doc_id, "text_chars": len(text), "text": text}


def d3_chunks(db, doc_id, cursor=None):
    """D3: chunks by chunk_index asc (missing last), chunk id asc. 10 per page with the whole content.
    Index d3: (doc_id, index_missing, chunk_index, _id)."""
    _check_id(doc_id, "doc")
    if not _exists(db.documents, doc_id):
        return NOT_FOUND

    def after(pos):
        missing, index, last_id = pos
        if missing:
            return {"index_missing": True, "_id": {"$gt": last_id}}
        return {"$or": [{"index_missing": False, "chunk_index": {"$gt": index}},
                        {"index_missing": False, "chunk_index": index, "_id": {"$gt": last_id}},
                        {"index_missing": True}]}

    return _list(db.chunks, "d3", {"doc_id": doc_id}, _snapshot(db), cursor, {"doc_id": doc_id}, after,
                 [("index_missing", 1), ("chunk_index", 1), ("_id", 1)], CHUNK_PAGE,
                 lambda r: (r["index_missing"], r["chunk_index"], r["_id"]),
                 lambda r: {"chunk_id": r["_id"], "doc_id": r["doc_id"], "chunk_index": r["chunk_index"],
                            "content": r["content"], "char_start": r["char_start"], "char_end": r["char_end"],
                            "token_count": r["token_count"]})


# ======================================================================= V: values
def v1_document_values(db, doc_id, value_type=None, cursor=None):
    """V1: values of a document by mention count desc, value id asc. 20 per page; continues D2.
    Index v1 (doc_id, mentions desc, value_id) or v1_type with the type filter."""
    _check_id(doc_id, "doc")
    query, params = {"doc_id": doc_id}, {"doc_id": doc_id}
    if value_type is not None:
        value_type = normalize_value_type(value_type)
        if value_type not in SUPPORTED_VALUE_TYPES:
            raise InvalidInput(f"value type must be one of {', '.join(SUPPORTED_VALUE_TYPES)}")
        query["type"] = params["value_type"] = value_type
    if not _exists(db.documents, doc_id):
        return NOT_FOUND
    return _list(db.value_docs, "v1", params, _snapshot(db), cursor, query,
                 lambda pos: {"$or": [{"mentions": {"$lt": pos[0]}},
                                      {"mentions": pos[0], "value_id": {"$gt": pos[1]}}]},
                 [("mentions", -1), ("value_id", 1)], PAGE,
                 lambda r: (r["mentions"], r["value_id"]), _value,
                 {"value_id": 1, "type": 1, "text": 1, "mentions": 1})


def v2_value_documents(db, value_id, dataset=None, date_from=None, date_to=None, undated_only=False, cursor=None):
    """V2: documents of one value, order as D1, 20 per page, keyset; deep pages read 21 index keys.
    Index v2 (value_id, date desc, doc_id) or v2_dataset. The card is a copy inside value_docs."""
    _check_value_id(value_id)
    query, params = _period_filter("date", date_from, date_to, undated_only)
    query["value_id"] = params["value_id"] = value_id
    if _text_filter(dataset, "dataset") is not None:
        query["dataset"] = params["dataset"] = dataset
    value = db.values.find_one({"_id": value_id}, {"type": 1, "text": 1})
    if value is None:
        return NOT_FOUND
    page = _list(db.value_docs, "v2", params, _snapshot(db), cursor, query,
                 lambda pos: _after_date_desc("date", "doc_id", pos),
                 [("date", -1), ("doc_id", 1)], PAGE,
                 lambda r: (_day(r["date"]), r["doc_id"]),
                 lambda r: {**_card(r["doc_id"], r["file_key"], r["dataset"], r["doc_type"], r["date"],
                                    r["date_status"]), "mentions": r["mentions"]},
                 {"doc_id": 1, "file_key": 1, "dataset": 1, "doc_type": 1, "date": 1, "date_status": 1,
                  "mentions": 1})
    return {"status": "ok", "value_id": value_id, "type": value["type"], "text": value["text"], **page}


def v3_value_overview(db, value_id):
    """V3: exact document and mention counts + all (dataset, year) groups over the whole archive.
    Precomputed at build in 'values' (max 410 groups), returned all at once."""
    _check_value_id(value_id)
    v = db.values.find_one({"_id": value_id})
    if v is None:
        return NOT_FOUND
    return {"status": "ok", "value_id": value_id, "type": v["type"], "text": v["text"],
            "doc_count": v["doc_count"], "mention_count": v["mention_count"], "groups": v["groups"]}


# ======================================================================= K: events
def _event_item(e):
    return {"event_id": e["_id"], "headline": e["headline"], "type": e["type"],
            "start": _day(e["start"]["value"]), "end": _day(e["end"]["value"]), "end_raw": e["end"]["raw"],
            "interval": e["interval"], "location": e["location"]}


K1_FIELDS = {"headline": 1, "type": 1, "start": 1, "end": 1, "interval": 1, "location": 1}


def k1_events(db, mode, event_type=None, date_from=None, date_to=None, cursor=None):
    """K1: range = events with start < to AND end_exclusive > from (period <= 31 days),
    ordered by start, id; undated / invalid_interval ordered by id. 20 per page."""
    params = {"mode": mode}
    if _text_filter(event_type, "event_type") is not None:
        params["event_type"] = event_type
    if mode == "range":
        if date_from is None or date_to is None:
            raise InvalidInput("mode range needs --from and --to")
        first, end = parse_period(date_from, date_to, max_days=K1_MAX_DAYS)
        params |= {"from": first.isoformat(), "to": end.isoformat()}
        query = {"interval": "valid", "start.value": {"$lt": to_bson(end)},
                 "end_exclusive": {"$gt": to_bson(first)}}
        sort = [("start.value", 1), ("_id", 1)]
        position_of = lambda e: (_day(e["start"]["value"]), e["_id"])          # noqa: E731

        def after(pos):
            s = to_bson(date.fromisoformat(pos[0]))
            return {"$or": [{"start.value": {"$gt": s}}, {"start.value": s, "_id": {"$gt": pos[1]}}]}
    elif mode in ("undated", "invalid_interval"):
        if date_from is not None or date_to is not None:
            raise InvalidInput(f"mode {mode} has no date filter")
        query = {"interval": "undated" if mode == "undated" else "invalid"}
        sort, position_of = [("_id", 1)], (lambda e: e["_id"])
        after = lambda last_id: {"_id": {"$gt": last_id}}                      # noqa: E731
    else:
        raise InvalidInput("mode must be range, undated or invalid_interval")
    if event_type is not None:
        query["type"] = event_type
    return _list(db.events, "k1", params, _snapshot(db), cursor, query, after, sort, PAGE,
                 position_of, _event_item, K1_FIELDS)


def k2_event_detail(db, event_id, participants_cursor=None, sources_cursor=None):
    """K2: event + raw dates + narrative + participants and sources, each list paged separately (20).
    One aggregate on one event document: $filter (after the cursor) + $slice (limit + 1) per array."""
    _check_id(event_id, "event")
    snapshot = _snapshot(db)
    p_after = cursors.decode(participants_cursor, "k2_participants", {"event_id": event_id}, snapshot)
    s_after = cursors.decode(sources_cursor, "k2_sources", {"event_id": event_id}, snapshot)

    def window(array, after):
        items = f"${array}" if after is None else \
            {"$filter": {"input": f"${array}", "cond": {"$gt": ["$$this.id", after]}}}
        return {"$slice": [items, PAGE + 1]}          # arrays are stored in id order

    rows = list(db.events.aggregate([
        {"$match": {"_id": event_id}},
        {"$project": {**K1_FIELDS, "narrative": 1,
                      "participants": window("participants", p_after), "sources": window("sources", s_after)}}]))
    if not rows:
        return NOT_FOUND
    e = rows[0]
    participants = make_page(e["participants"], PAGE, lambda p: p["id"],
                             lambda pos: cursors.encode("k2_participants", {"event_id": event_id}, snapshot, pos))
    sources = make_page(e["sources"], PAGE, lambda s: s["id"],
                        lambda pos: cursors.encode("k2_sources", {"event_id": event_id}, snapshot, pos))
    participants["items"] = [{"participant_id": p["id"], "name": p["name"], "role": p["role"]}
                             for p in participants["items"]]
    sources["items"] = [{"source_id": s["id"], "file_key": s["file_key"], "doc_ref_status": s["doc_ref_status"],
                         "doc_id": s["doc_id"]} for s in sources["items"]]
    return {"status": "ok", **_event_item(e), "start_raw": e["start"]["raw"], "narrative": e["narrative"],
            "participants": participants, "sources": sources}


# ======================================================================= F: transactions
def _transaction_filter(dataset, date_from, date_to, undated_only, currency, category):
    query, params = _period_filter("date.value", date_from, date_to, undated_only)
    for field, value in (("dataset", dataset), ("currency", currency), ("category", category)):
        if _text_filter(value, field) is not None:
            query[field] = params[field] = value        # a missing value never matches a given value
    return query, params


def f1_transactions(db, dataset=None, date_from=None, date_to=None, undated_only=False,
                    currency=None, category=None, doc_id=None, cursor=None):
    """F1: transactions by own usable date desc, undated last, transaction id asc. 20 per page.
    Index f1_doc (doc_id, date.value desc, _id) from D2, otherwise f1 (date.value desc, _id)."""
    query, params = _transaction_filter(dataset, date_from, date_to, undated_only, currency, category)
    if doc_id is not None:
        _check_id(doc_id, "doc")
        if not _exists(db.documents, doc_id):
            return NOT_FOUND
        query["doc_id"] = params["doc_id"] = doc_id
    return _list(db.transactions, "f1", params, _snapshot(db), cursor, query,
                 lambda pos: _after_date_desc("date.value", "_id", pos),
                 [("date.value", -1), ("_id", 1)], PAGE,
                 lambda t: (_day(t["date"]["value"]), t["_id"]),
                 lambda t: {"txn_id": t["_id"], "dataset": t["dataset"], "date": _day(t["date"]["value"]),
                            "date_status": t["date"]["status"], "amount": money_str(t["amount"]),
                            "currency": t["currency"], "merchant": t["merchant"], "category": t["category"],
                            "file_key": t["file_key"], "doc_id": t["doc_id"], "doc_ref_status": t["doc_ref_status"]},
                 {"dataset": 1, "date": 1, "amount": 1, "currency": 1, "merchant": 1, "category": 1,
                  "file_key": 1, "doc_id": 1, "doc_ref_status": 1})


def f2_monthly_summary(db, dataset=None, date_from=None, date_to=None, undated_only=False,
                       currency=None, category=None):
    """F2: groups (dataset, YYYY-MM, currency, category): count, known / missing amounts, exact sum.
    Computed at read time (49 770 transactions); all groups returned at once.
    Order: dataset, month, currency, category asc, missing values last."""
    query, _ = _transaction_filter(dataset, date_from, date_to, undated_only, currency, category)
    _snapshot(db)
    null_last = lambda field: {"$cond": [{"$eq": [f"$_id.{field}", None]}, 1, 0]}   # noqa: E731
    groups = db.transactions.aggregate([
        {"$match": query},
        {"$group": {"_id": {"dataset": "$dataset", "month": "$month", "currency": "$currency",
                            "category": "$category"},
                    "count": {"$sum": 1},
                    "known": {"$sum": {"$cond": [{"$eq": ["$amount", None]}, 0, 1]}},
                    "sum": {"$sum": "$amount"}}},            # $sum skips null; Decimal128 stays exact
        {"$set": {"n1": null_last("dataset"), "n2": null_last("month"), "n3": null_last("currency"),
                  "n4": null_last("category")}},
        {"$sort": {"n1": 1, "_id.dataset": 1, "n2": 1, "_id.month": 1, "n3": 1, "_id.currency": 1,
                   "n4": 1, "_id.category": 1}},
    ])
    items = [{**g["_id"], "count": g["count"], "known_amounts": g["known"],
              "missing_amounts": g["count"] - g["known"],
              "sum": money_str(g["sum"]) if g["known"] else None} for g in groups]
    return {"status": "ok", "groups": items}


# ======================================================================= command line
def _json_default(value):
    if isinstance(value, Decimal128):
        return money_str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError(f"not JSON serializable: {type(value).__name__}")


def _parser():
    p = argparse.ArgumentParser(prog="python -m z3.ops")
    sub = p.add_subparsers(dest="op", required=True)

    def period(s):
        s.add_argument("--from", dest="date_from")
        s.add_argument("--to", dest="date_to")
        s.add_argument("--undated-only", action="store_true")

    s = sub.add_parser("d1"); s.add_argument("--dataset"); s.add_argument("--doc-type"); period(s); s.add_argument("--cursor")
    s = sub.add_parser("d2"); s.add_argument("doc_id"); s.add_argument("--events-cursor")
    s = sub.add_parser("text"); s.add_argument("doc_id")
    s = sub.add_parser("d3"); s.add_argument("doc_id"); s.add_argument("--cursor")
    s = sub.add_parser("v1"); s.add_argument("doc_id"); s.add_argument("--value-type"); s.add_argument("--cursor")
    s = sub.add_parser("v2"); s.add_argument("value_id"); s.add_argument("--dataset"); period(s); s.add_argument("--cursor")
    s = sub.add_parser("v3"); s.add_argument("value_id")
    s = sub.add_parser("k1"); s.add_argument("mode")
    s.add_argument("--event-type"); s.add_argument("--from", dest="date_from"); s.add_argument("--to", dest="date_to")
    s.add_argument("--cursor")
    s = sub.add_parser("k2"); s.add_argument("event_id"); s.add_argument("--participants-cursor"); s.add_argument("--sources-cursor")
    s = sub.add_parser("f1"); s.add_argument("--dataset"); period(s); s.add_argument("--currency")
    s.add_argument("--category"); s.add_argument("--doc-id"); s.add_argument("--cursor")
    s = sub.add_parser("f2"); s.add_argument("--dataset"); period(s); s.add_argument("--currency"); s.add_argument("--category")
    return p


OPERATIONS = {"d1": d1_documents, "d2": d2_document_detail, "text": full_text, "d3": d3_chunks,
              "v1": v1_document_values, "v2": v2_value_documents, "v3": v3_value_overview,
              "k1": k1_events, "k2": k2_event_detail, "f1": f1_transactions, "f2": f2_monthly_summary}


def run(db, op, **args):
    """One operation; invalid input becomes an error answer (used by the CLI and the checks)."""
    try:
        return OPERATIONS[op](db, **args)
    except (InvalidInput, InvalidCursor, InvalidDate, InvalidId) as error:
        return {"status": "error", "error": str(error)}


def main(argv=None):
    args = vars(_parser().parse_args(argv))
    answer = run(mongo_db(), args.pop("op"), **args)
    sys.stdout.reconfigure(encoding="utf-8")
    json.dump(answer, sys.stdout, ensure_ascii=False, indent=2, default=_json_default)
    print()
    return 1 if answer.get("status") == "error" else 0


if __name__ == "__main__":
    sys.exit(main())
