"""View Finance: F1 list of transactions, F2 monthly summary."""
from app.common import PAGE, after_date, check_id, date_filter, day_to_text, make_page, money_to_text, read_cursor


def transaction_filter(dataset, date_from, date_to, undated_only, currency, category):
    """Filters that F1 and F2 have in common."""
    query = date_filter(date_from, date_to, undated_only)
    if dataset is not None:
        query["dataset"] = dataset
    if currency is not None:
        query["currency"] = currency
    if category is not None:
        query["category"] = category
    return query


def f1(db, dataset=None, date_from=None, date_to=None, undated_only=False, currency=None, category=None,
       doc_id=None, cursor=None):
    """F1: list of transactions. The newest are first, transactions without a date are last."""
    query = transaction_filter(dataset, date_from, date_to, undated_only, currency, category)
    if doc_id is not None:
        check_id(doc_id, "doc")
        if db.documents.find_one({"_id": doc_id}, {"_id": 1}) is None:
            return {"status": "not_found"}
        query["doc_id"] = doc_id

    after = {}
    if cursor:
        last = read_cursor(db, "f1", query, cursor)
        after = after_date(last["date"], "_id", last["txn_id"])

    rows = db.transactions.find({"$and": [query, after]}).sort([("date", -1), ("_id", 1)]).limit(PAGE + 1)
    items = []
    for row in rows:
        items.append({
            "txn_id": row["_id"],
            "dataset": row["dataset"],
            "date": day_to_text(row["date"]),
            "date_status": row["date_status"],
            "amount": money_to_text(row["amount"]),
            "currency": row["currency"],
            "merchant": row["merchant"],
            "category": row["category"],
            "file_key": row["file_key"],
            "doc_id": row["doc_id"],
            "doc_status": row["doc_status"],
        })
    return make_page(db, "f1", query, items, PAGE, ["date", "txn_id"])


def missing_last(group):
    """Order of the groups in F2: ascending, a missing value (None) is after all other values."""
    order = []
    for name in ["dataset", "month", "currency", "category"]:
        order.append((group[name] is None, group[name] or ""))
    return order


def f2(db, dataset=None, date_from=None, date_to=None, undated_only=False, currency=None, category=None):
    """F2: monthly summary. It is computed now from the transactions, we return all groups at once."""
    rows = db.transactions.aggregate([
        {"$match": transaction_filter(dataset, date_from, date_to, undated_only, currency, category)},
        {"$group": {
            "_id": {"dataset": "$dataset", "month": "$month", "currency": "$currency", "category": "$category"},
            "count": {"$sum": 1},
            "known": {"$sum": {"$cond": [{"$eq": ["$amount", None]}, 0, 1]}},
            "sum": {"$sum": "$amount"},                    # $sum skips the missing amounts
        }},
    ])
    groups = []
    for row in rows:
        groups.append({
            "dataset": row["_id"]["dataset"],
            "month": row["_id"]["month"],
            "currency": row["_id"]["currency"],
            "category": row["_id"]["category"],
            "count": row["count"],
            "known_amounts": row["known"],
            "missing_amounts": row["count"] - row["known"],
            "sum": money_to_text(row["sum"]) if row["known"] > 0 else None,
        })
    return {"groups": sorted(groups, key=missing_last)}
