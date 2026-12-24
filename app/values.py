"""View Names and mentions: V1 values of a document, V2 documents of a value, V3 summary of a value."""
from app.common import PAGE, after_date, check_id, date_filter, make_page, normalize_type, read_cursor
from app.documents import make_card


def v1(db, doc_id, value_type=None, cursor=None):
    """V1: values of one document, the most mentioned first. Continues the 10 values from D2."""
    check_id(doc_id, "doc")
    if db.documents.find_one({"_id": doc_id}, {"_id": 1}) is None:
        return {"status": "not_found"}

    query = {"doc_id": doc_id}
    if value_type is not None:
        query["type"] = normalize_type(value_type)
        if query["type"] is None:
            raise ValueError(f"unknown type of value: {value_type}")

    after = {}
    if cursor:
        last = read_cursor(db, "v1", query, cursor)
        after = {"$or": [
            {"mentions": {"$lt": last["mentions"]}},
            {"mentions": last["mentions"], "value_id": {"$gt": last["value_id"]}},
        ]}

    rows = db.value_docs.find({"$and": [query, after]}).sort([("mentions", -1), ("value_id", 1)]).limit(PAGE + 1)
    items = []
    for row in rows:
        items.append({"value_id": row["value_id"], "type": row["type"], "text": row["text"],
                      "mentions": row["mentions"]})
    return make_page(db, "v1", query, items, PAGE, ["mentions", "value_id"])


def v2(db, value_id, dataset=None, date_from=None, date_to=None, undated_only=False, cursor=None):
    """V2: documents of one value. The same order and the same cards as in D1."""
    check_id(value_id, "val")
    value = db.values.find_one({"_id": value_id}, {"type": 1, "text": 1})
    if value is None:
        return {"status": "not_found"}

    query = {"value_id": value_id, **date_filter(date_from, date_to, undated_only)}
    if dataset is not None:
        query["dataset"] = dataset

    after = {}
    if cursor:
        last = read_cursor(db, "v2", query, cursor)
        after = after_date(last["date"], "doc_id", last["doc_id"])

    rows = db.value_docs.find({"$and": [query, after]}).sort([("date", -1), ("doc_id", 1)]).limit(PAGE + 1)
    items = [{**make_card(row, row["doc_id"]), "mentions": row["mentions"]} for row in rows]
    return {
        "value_id": value_id,
        "type": value["type"],
        "text": value["text"],
        **make_page(db, "v2", query, items, PAGE, ["date", "doc_id"]),
    }


def by_dataset_and_year(group):
    """Order of the groups in V3. The unknown year (None) is the last one in its dataset."""
    return group["dataset"], group["year"] is None, group["year"] or 0


def v3(db, value_id):
    """V3: exact summary of one value. It was computed during the import, we return all groups at once."""
    check_id(value_id, "val")
    value = db.values.find_one({"_id": value_id})
    if value is None:
        return {"status": "not_found"}
    return {
        "value_id": value_id,
        "type": value["type"],
        "text": value["text"],
        "doc_count": value["doc_count"],
        "mention_count": value["mention_count"],
        "groups": sorted(value["groups"], key=by_dataset_and_year),
    }
