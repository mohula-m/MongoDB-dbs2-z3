"""Rules (validators) and indexes of the MongoDB collections.

A validator is a condition like in find(). The server refuses a document that does not match it.
"""
from pymongo import IndexModel

from app.common import VALUE_TYPES

SCHEMA_VERSION = "2.0"

# there is a date exactly when its status is "usable"
DATE_RULE = {"$or": [
    {"date": {"$type": "date"}, "date_status": "usable"},
    {"date": {"$type": "null"}, "date_status": {"$in": ["missing", "imprecise", "unparseable", "out_of_window"]}},
]}

# there is a document ID exactly when the link is "resolved"
LINK_RULE = {"$or": [
    {"doc_id": {"$regex": "^doc:[0-9]{20}$"}, "doc_status": "resolved"},
    {"doc_id": {"$type": "null"}, "doc_status": "not_found"},
]}

# one pair value + document can be stored only once, because both IDs are in its _id
PAIR_RULE = {"$expr": {"$eq": ["$_id", {"$concat": ["$value_id", "|", "$doc_id"]}]}}

VALIDATORS = {
    "documents": {
        "_id": {"$regex": "^doc:[0-9]{20}$"},
        "file_key": {"$type": "string"},
        "dataset": {"$type": "string"},
        "top_values": {"$type": "array"},
        "top_values.10": {"$exists": False},          # at most 10 values (positions 0 to 9)
        "$and": [DATE_RULE],
    },
    "texts": {
        "_id": {"$regex": "^doc:[0-9]{20}$"},
        "text": {"$type": ["string", "null"]},
    },
    "chunks": {
        "_id": {"$regex": "^chunk:[0-9]{20}$"},
        "doc_id": {"$regex": "^doc:[0-9]{20}$"},
        "chunk_index": {"$type": ["int", "null"]},
        "content": {"$type": "string"},
    },
    "mentions": {
        "_id": {"$regex": "^mention:[0-9]{20}$"},
        "$and": [LINK_RULE],
    },
    "value_docs": {
        "value_id": {"$regex": "^val:[0-9a-f]{16}$"},
        "doc_id": {"$regex": "^doc:[0-9]{20}$"},
        "type": {"$in": VALUE_TYPES},
        "mentions": {"$gte": 1},
        "$and": [DATE_RULE, PAIR_RULE],
    },
    "values": {
        "_id": {"$regex": "^val:[0-9a-f]{16}$"},
        "type": {"$in": VALUE_TYPES},
        "doc_count": {"$gte": 1},
        "mention_count": {"$gte": 1},
        "groups": {"$type": "array"},
    },
    "events": {
        "_id": {"$regex": "^event:[0-9]{20}$"},
        "interval_state": {"$in": ["valid", "undated", "invalid_interval"]},
        "participants": {"$type": "array"},
        "sources": {"$type": "array"},
    },
    "transactions": {
        "_id": {"$regex": "^txn:[0-9]{20}$"},
        "amount": {"$type": ["decimal", "null"]},     # never a float
        "$and": [DATE_RULE, LINK_RULE],
    },
    "communication_records": {
        "_id": {"$regex": "^comm:[0-9]{20}$"},
        "$and": [DATE_RULE, LINK_RULE],
    },
}

# Fields that we compare with "=" are first, then the fields of the required order.
# The page is then one continuous part of the index and nothing has to be sorted.
# 1 = ascending, -1 = descending (null is last).
INDEXES = {
    "documents": [
        IndexModel("file_key", unique=True),                     # one document for one source file
        IndexModel([("date", -1), ("_id", 1)], name="d1"),
        IndexModel([("dataset", 1), ("date", -1), ("_id", 1)], name="d1_dataset"),
        IndexModel([("doc_type", 1), ("date", -1), ("_id", 1)], name="d1_type"),
        IndexModel([("dataset", 1), ("doc_type", 1), ("date", -1), ("_id", 1)], name="d1_dataset_type"),
    ],
    "chunks": [
        IndexModel([("doc_id", 1), ("index_missing", 1), ("chunk_index", 1), ("_id", 1)], name="d3"),
    ],
    "value_docs": [
        IndexModel([("doc_id", 1), ("mentions", -1), ("value_id", 1)], name="v1"),
        IndexModel([("doc_id", 1), ("type", 1), ("mentions", -1), ("value_id", 1)], name="v1_type"),
        IndexModel([("value_id", 1), ("date", -1), ("doc_id", 1)], name="v2"),
        IndexModel([("value_id", 1), ("dataset", 1), ("date", -1), ("doc_id", 1)], name="v2_dataset"),
    ],
    "events": [
        IndexModel([("sources.doc_id", 1), ("_id", 1)], name="d2_events"),     # finds an event by any of its documents
        IndexModel([("interval_state", 1), ("start", 1), ("_id", 1)], name="k1_range"),
        IndexModel([("interval_state", 1), ("_id", 1)], name="k1_other"),
    ],
    "transactions": [
        IndexModel([("date", -1), ("_id", 1)], name="f1"),
        IndexModel([("doc_id", 1), ("date", -1), ("_id", 1)], name="f1_document"),
    ],
}


def new_collection(db, name):
    """Deletes the old collection and creates an empty one with its rules."""
    db.drop_collection(name)
    db.create_collection(name, validator=VALIDATORS.get(name, {}))


def create_indexes(db, name):
    """Called when the data are already in the collection. MongoDB reads it once and makes all indexes together."""
    if name in INDEXES:
        db[name].create_indexes(INDEXES[name])
