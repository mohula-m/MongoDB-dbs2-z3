"""Collections, server validators and indexes of the Z3 model (docs/checkpoint.md, sections 1 and 3).

Validators ($jsonSchema, validationAction=error) enforce the essential rules of the model:
ID patterns with namespaces, date status <-> value, Decimal128 money, supported value types,
mentions >= 1. Every index is justified by an operation (D1-F2) or by a unique rule.
"""
from pymongo import ASCENDING as ASC, DESCENDING as DESC

from z3.dates import STATUSES, USABLE
from z3.normalize import SUPPORTED_VALUE_TYPES

SCHEMA_VERSION = "1.0.0"   # raise on every change of the model; stored in build_meta


# ---------------------------------------------------------------- building blocks
def logical_id(namespace):
    return {"bsonType": "string", "pattern": f"^{namespace}:[0-9]{{20}}$"}


def nullable(schema):
    return {"oneOf": [{"bsonType": "null"}, schema]}


VALUE_ID = {"bsonType": "string", "pattern": "^val:[0-9a-f]{16,64}$"}
TEXT = {"bsonType": "string"}
INT = ["int", "long"]               # Python int -> int32 or int64, whichever fits
INT_OR_NULL = ["int", "long", "null"]
TEXT_OR_NULL = {"bsonType": ["string", "null"]}
DATE_OR_NULL = {"bsonType": ["date", "null"]}
MONEY_OR_NULL = {"bsonType": ["decimal", "null"]}
DOC_REF_STATUS = {"enum": ["resolved", "not_found"]}

# {raw, value, status}: a value exists exactly when the status is 'usable'
DATE = {
    "bsonType": "object",
    "required": ["raw", "value", "status"],
    "properties": {"raw": TEXT_OR_NULL, "status": {"enum": list(STATUSES)}},
    "oneOf": [
        {"properties": {"status": {"enum": [USABLE]}, "value": {"bsonType": "date"}}},
        {"properties": {"status": {"enum": [s for s in STATUSES if s != USABLE]},
                        "value": {"bsonType": "null"}}},
    ],
}

DOC_TYPE = {"bsonType": "object", "required": ["raw", "norm"],
            "properties": {"raw": TEXT_OR_NULL, "norm": TEXT_OR_NULL}}

# a reference to a document: doc_id is set exactly when the reference is resolved
DOC_REF = {"oneOf": [
    {"properties": {"doc_ref_status": {"enum": ["resolved"]}, "doc_id": logical_id("doc")}},
    {"properties": {"doc_ref_status": {"enum": ["not_found"]}, "doc_id": {"bsonType": "null"}}},
]}

TOP_VALUE = {"bsonType": "object", "required": ["value_id", "type", "text", "mentions"],
             "properties": {"value_id": VALUE_ID, "type": {"enum": list(SUPPORTED_VALUE_TYPES)},
                            "text": TEXT, "mentions": {"bsonType": INT, "minimum": 1}}}


def obj(required, properties, **extra):
    return {"bsonType": "object", "required": required, "properties": properties, **extra}


# ---------------------------------------------------------------- validators
# collection -> validator document (a $jsonSchema, optionally with an $expr rule)
VALIDATORS = {
    "documents": {"$jsonSchema": obj(
        ["_id", "file_key", "dataset", "doc_type", "date", "text_chars", "text_parts", "preview",
         "has_more_text", "top_values", "top_values_has_more"],
        {"_id": logical_id("doc"), "file_key": TEXT, "dataset": TEXT, "doc_type": DOC_TYPE, "date": DATE,
         "text_chars": {"bsonType": INT, "minimum": 0}, "text_parts": {"bsonType": INT, "minimum": 0},
         "preview": TEXT, "has_more_text": {"bsonType": "bool"},
         "top_values": {"bsonType": "array", "maxItems": 10, "items": TOP_VALUE},
         "top_values_has_more": {"bsonType": "bool"}})},

    "doc_texts": {"$jsonSchema": obj(
        ["_id", "doc_id", "part", "text"],
        {"_id": {"bsonType": "string", "pattern": "^doc:[0-9]{20}:[0-9]{4}$"}, "doc_id": logical_id("doc"),
         "part": {"bsonType": INT, "minimum": 0}, "text": TEXT})},

    "chunks": {"$jsonSchema": obj(
        ["_id", "doc_id", "chunk_index", "index_missing", "content"],
        {"_id": logical_id("chunk"), "doc_id": logical_id("doc"), "chunk_index": {"bsonType": INT_OR_NULL},
         "index_missing": {"bsonType": "bool"}, "content": TEXT,
         "char_start": {"bsonType": INT_OR_NULL}, "char_end": {"bsonType": INT_OR_NULL},
         "token_count": {"bsonType": INT_OR_NULL}})},

    "mentions": {"$jsonSchema": obj(
        ["_id", "raw_doc_id", "doc_id", "doc_ref_status", "type_raw", "value_raw", "value_id", "linked"],
        {"_id": logical_id("mention"), "raw_doc_id": logical_id("doc"), "doc_ref_status": DOC_REF_STATUS,
         "type_raw": TEXT, "value_raw": TEXT, "value_id": nullable(VALUE_ID), "linked": {"bsonType": "bool"}},
        **DOC_REF)},

    "value_docs": {
        "$jsonSchema": obj(
            ["_id", "value_id", "doc_id", "type", "text", "mentions", "file_key", "dataset", "doc_type",
             "date", "date_status"],
            {"_id": TEXT, "value_id": VALUE_ID, "doc_id": logical_id("doc"),
             "type": {"enum": list(SUPPORTED_VALUE_TYPES)}, "text": {"bsonType": "string", "minLength": 1},
             "mentions": {"bsonType": INT, "minimum": 1}, "file_key": TEXT, "dataset": TEXT,
             "doc_type": DOC_TYPE, "date": DATE_OR_NULL, "date_status": {"enum": list(STATUSES)}}),
        # one document per pair: the _id is built from both IDs
        "$expr": {"$eq": ["$_id", {"$concat": ["$value_id", "|", "$doc_id"]}]}},

    "values": {"$jsonSchema": obj(
        ["_id", "type", "text", "doc_count", "mention_count", "groups"],
        {"_id": VALUE_ID, "type": {"enum": list(SUPPORTED_VALUE_TYPES)}, "text": TEXT,
         "doc_count": {"bsonType": INT, "minimum": 1}, "mention_count": {"bsonType": INT, "minimum": 1},
         "groups": {"bsonType": "array", "minItems": 1, "items": obj(
             ["dataset", "year", "docs"],
             {"dataset": TEXT, "year": {"bsonType": INT_OR_NULL},
              "docs": {"bsonType": INT, "minimum": 1}})}})},

    "events": {"$jsonSchema": obj(
        ["_id", "type", "track", "headline", "start", "end", "interval", "end_exclusive", "participants",
         "sources"],
        {"_id": logical_id("event"), "type": TEXT, "track": TEXT, "headline": TEXT_OR_NULL,
         "start": DATE, "end": DATE, "interval": {"enum": ["valid", "undated", "invalid"]},
         "end_exclusive": DATE_OR_NULL, "amount": MONEY_OR_NULL,
         "participants": {"bsonType": "array", "items": obj(
             ["id", "name", "role"], {"id": logical_id("evp"), "name": TEXT, "role": TEXT})},
         "sources": {"bsonType": "array", "items": obj(
             ["id", "file_key", "doc_ref_status", "doc_id"],
             {"id": logical_id("evs"), "file_key": TEXT, "doc_ref_status": DOC_REF_STATUS}, **DOC_REF)}})},

    "transactions": {"$jsonSchema": obj(
        ["_id", "file_key", "doc_ref_status", "doc_id", "dataset", "date", "month", "amount", "currency"],
        {"_id": logical_id("txn"), "file_key": TEXT, "doc_ref_status": DOC_REF_STATUS, "dataset": TEXT_OR_NULL,
         "date": DATE, "month": {"oneOf": [{"bsonType": "null"},
                                           {"bsonType": "string", "pattern": "^[0-9]{4}-[0-9]{2}$"}]},
         "amount": MONEY_OR_NULL, "currency": TEXT},
        **DOC_REF)},

    "communication_records": {"$jsonSchema": obj(
        ["_id", "file_key", "doc_ref_status", "doc_id", "record_type", "call_date"],
        {"_id": logical_id("comm"), "file_key": TEXT, "doc_ref_status": DOC_REF_STATUS,
         "record_type": TEXT_OR_NULL, "call_date": DATE, "charge": MONEY_OR_NULL},
        **DOC_REF)},
}


# ---------------------------------------------------------------- indexes
# collection -> list of (keys, options). Created after the data is loaded (faster than per insert).
INDEXES = {
    "documents": [
        ([("file_key", ASC)], {"name": "file_key_unique", "unique": True}),
        ([("date.value", DESC), ("_id", ASC)], {"name": "d1"}),
        ([("dataset", ASC), ("date.value", DESC), ("_id", ASC)], {"name": "d1_dataset"}),
        ([("doc_type.norm", ASC), ("date.value", DESC), ("_id", ASC)], {"name": "d1_type"}),
        ([("dataset", ASC), ("doc_type.norm", ASC), ("date.value", DESC), ("_id", ASC)],
         {"name": "d1_dataset_type"}),
    ],
    "doc_texts": [
        ([("doc_id", ASC), ("part", ASC)], {"name": "text_parts_unique", "unique": True}),
    ],
    "chunks": [
        ([("doc_id", ASC), ("index_missing", ASC), ("chunk_index", ASC), ("_id", ASC)], {"name": "d3"}),
    ],
    "value_docs": [
        ([("doc_id", ASC), ("mentions", DESC), ("value_id", ASC)], {"name": "v1"}),
        ([("doc_id", ASC), ("type", ASC), ("mentions", DESC), ("value_id", ASC)], {"name": "v1_type"}),
        ([("value_id", ASC), ("date", DESC), ("doc_id", ASC)], {"name": "v2"}),
        ([("value_id", ASC), ("dataset", ASC), ("date", DESC), ("doc_id", ASC)], {"name": "v2_dataset"}),
    ],
    "events": [
        ([("sources.doc_id", ASC), ("_id", ASC)], {"name": "d2_events"}),
        ([("interval", ASC), ("start.value", ASC), ("_id", ASC)], {"name": "k1"}),
        ([("interval", ASC), ("type", ASC), ("start.value", ASC), ("_id", ASC)], {"name": "k1_type"}),
        ([("interval", ASC), ("_id", ASC)], {"name": "k1_by_id"}),
    ],
    "transactions": [
        ([("doc_id", ASC), ("date.value", DESC), ("_id", ASC)], {"name": "f1_doc"}),
        ([("date.value", DESC), ("_id", ASC)], {"name": "f1"}),
    ],
    "communication_records": [
        ([("doc_id", ASC)], {"name": "comm_doc"}),
    ],
}


def create_collections(db):
    existing = set(db.list_collection_names())
    for name, validator in VALIDATORS.items():
        if name in existing:
            db.command("collMod", name, validator=validator, validationAction="error")
        else:
            db.create_collection(name, validator=validator, validationAction="error")


def create_indexes(db):
    for name, indexes in INDEXES.items():
        for keys, options in indexes:
            db[name].create_index(keys, **options)
