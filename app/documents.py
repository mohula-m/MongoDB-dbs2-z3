"""View Documents: D1 list, D2 detail, D3 chunks and the full text."""
from app.common import (PAGE, after_date, check_id, date_filter, day_to_text, make_cursor, make_page, normalize_text,
                        read_cursor)


def make_card(row, doc_id):
    """The card of a document in D1, D2 and V2."""
    return {
        "doc_id": doc_id,
        "file_key": row["file_key"],
        "dataset": row["dataset"],
        "doc_type_raw": row["doc_type_raw"],
        "doc_type": row["doc_type"],
        "date": day_to_text(row["date"]),
        "date_status": row["date_status"],
    }


def d1(db, dataset=None, doc_type=None, date_from=None, date_to=None, undated_only=False, cursor=None):
    """D1: list of documents. The newest are first, documents without a date are last."""
    query = date_filter(date_from, date_to, undated_only)
    if dataset is not None:
        query["dataset"] = dataset
    if doc_type is not None:
        query["doc_type"] = normalize_text(doc_type)

    after = {}
    if cursor:
        last = read_cursor(db, "d1", query, cursor)
        after = after_date(last["date"], "_id", last["doc_id"])

    not_shown = {"preview": 0, "top_values": 0}            # they are only in the detail (D2)
    rows = db.documents.find({"$and": [query, after]}, not_shown).sort([("date", -1), ("_id", 1)]).limit(PAGE + 1)
    items = [make_card(row, row["_id"]) for row in rows]
    return make_page(db, "d1", query, items, PAGE, ["date", "doc_id"])


def d2(db, doc_id, events_cursor=None):
    """D2: detail of a document with 10 most mentioned values and 20 related events."""
    check_id(doc_id, "doc")
    document = db.documents.find_one({"_id": doc_id})
    if document is None:
        return {"status": "not_found"}

    # the values are already sorted and stored in the document, V1 continues after the last one
    values_cursor = None
    if document["has_more_values"]:
        last = document["top_values"][-1]
        values_cursor = make_cursor(db, "v1", {"doc_id": doc_id},
                                    {"mentions": last["mentions"], "value_id": last["value_id"]})

    # events that have this document in their sources
    query = {"sources.doc_id": doc_id}
    after = {}
    if events_cursor:
        last = read_cursor(db, "d2", query, events_cursor)
        after = {"_id": {"$gt": last["event_id"]}}
    rows = db.events.find({"$and": [query, after]}, {"headline": 1}).sort("_id", 1).limit(PAGE + 1)
    events = [{"event_id": row["_id"], "headline": row["headline"]} for row in rows]

    return {
        **make_card(document, doc_id),
        "date_raw": document["date_raw"],
        "preview": document["preview"],
        "has_more_text": document["has_more_text"],
        "values": {"items": document["top_values"], "has_more": document["has_more_values"],
                   "next_cursor": values_cursor},
        "events": make_page(db, "d2", query, events, PAGE, ["event_id"]),
    }


def full_text(db, doc_id):
    """The whole original text, opened from D2."""
    check_id(doc_id, "doc")
    row = db.texts.find_one({"_id": doc_id})
    if row is None:
        return {"status": "not_found"}
    return {"doc_id": doc_id, "text": row["text"]}


def d3(db, doc_id, cursor=None):
    """D3: chunks of a document, 10 on a page. Chunks without an index are last."""
    check_id(doc_id, "doc")
    if db.documents.find_one({"_id": doc_id}, {"_id": 1}) is None:
        return {"status": "not_found"}

    query = {"doc_id": doc_id}
    after = {}
    if cursor:
        last = read_cursor(db, "d3", query, cursor)
        if last["chunk_index"] is None:
            after = {"index_missing": True, "_id": {"$gt": last["chunk_id"]}}
        else:
            after = {"$or": [
                {"index_missing": False, "chunk_index": {"$gt": last["chunk_index"]}},
                {"index_missing": False, "chunk_index": last["chunk_index"], "_id": {"$gt": last["chunk_id"]}},
                {"index_missing": True},
            ]}

    rows = (db.chunks.find({"$and": [query, after]})
            .sort([("index_missing", 1), ("chunk_index", 1), ("_id", 1)]).limit(10 + 1))
    items = []
    for row in rows:
        items.append({
            "chunk_id": row["_id"],
            "doc_id": row["doc_id"],
            "chunk_index": row["chunk_index"],
            "content": row["content"],
            "char_start": row["char_start"],
            "char_end": row["char_end"],
            "token_count": row["token_count"],
        })
    return make_page(db, "d3", query, items, 10, ["chunk_index", "chunk_id"])
