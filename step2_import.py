"""Step 2: import from PostgreSQL (Z1) into MongoDB.

Run:  python step2_import.py                     everything (about 20 minutes)
      python step2_import.py transactions        only one part (after a fix in the source)

Every part deletes its old collections and fills them again, so it can be repeated
and nothing is stored twice.
"""
import sys
import time
import unicodedata
from datetime import date, datetime, timedelta
from decimal import Decimal

from bson.decimal128 import Decimal128

from app.common import (SOURCE_REVISION, check_day, connect_mongo, connect_postgres, make_id, make_value_id,
                        normalize_text, normalize_type)
from app.schema import SCHEMA_VERSION, create_indexes, new_collection

PARTS = ["documents", "chunks", "mentions", "events", "transactions", "communication_records", "other"]


# ------------------------------------------------------------ helpers

def read_rows(pg, sql):
    """Reads a big table in small pieces, so it does not have to fit into memory."""
    cursor = pg.cursor(name="import")        # a cursor with a name stays on the server
    cursor.itersize = 1000
    cursor.execute(sql)
    for row in cursor:
        yield row
    cursor.close()


def import_table(pg, db, name, sql, make_document):
    """PostgreSQL rows -> MongoDB collection. The function make_document changes one row to one document."""
    new_collection(db, name)
    documents = []
    for row in read_rows(pg, sql):
        documents.append(make_document(row))
        if len(documents) == 1000:
            db[name].insert_many(documents)
            documents = []
    if documents:
        db[name].insert_many(documents)
    create_indexes(db, name)


def to_mongo(value):
    """MongoDB does not know two types of PostgreSQL: decimal number and day without time."""
    if isinstance(value, Decimal):
        return Decimal128(value)                               # exact, not a float
    if isinstance(value, date) and not isinstance(value, datetime):
        return datetime(value.year, value.month, value.day)    # midnight of that day
    return value


def copy_columns(row, names):
    """Columns that no operation needs. We only keep them."""
    return {name: to_mongo(row[name]) for name in names}


def copy_row(row):
    return copy_columns(row, row.keys())


# ------------------------------------------------------------ documents and their values

def card_from_postgres(row):
    """The card of a document. D1, D2 and V2 show the same card."""
    if row["date_status"] == "unparsed":
        day, status = None, "unparseable"
    elif row["date_status"] == "parsed" and row["date_precision"] != "day":
        day, status = None, "imprecise"           # only a year or a month, we do not guess the day
    else:
        day, status = check_day(to_mongo(row["date_from"]))
    return {
        "file_key": row["file_key"],
        "dataset": row["dataset"],
        "doc_type_raw": row["document_type"],
        "doc_type": normalize_text(row["document_type"]),
        "date": day,
        "date_status": status,
    }


def by_mentions(value):
    """Order of values in D2 and V1: most mentions first, then the ID."""
    return -value["mentions"], value["value_id"]


def count_values(types, texts):
    """All mentions of one document -> its different values with the number of mentions."""
    values = {}
    for original_type, original_text in zip(types, texts):
        value_type = normalize_type(original_type)
        text = normalize_text(original_text)
        if value_type and text:
            value_id = make_value_id(value_type, text)
            if value_id not in values:
                values[value_id] = {"value_id": value_id, "type": value_type, "text": text, "mentions": 0}
            values[value_id]["mentions"] += 1
    return sorted(values.values(), key=by_mentions)


def import_documents(pg, db):
    """One row = one document and all its mentions (two arrays: types and texts).
    From one row we make the document, its full text and its pairs value + document."""
    for name in ["documents", "texts", "value_docs"]:
        new_collection(db, name)
    documents, texts, value_docs = [], [], []

    for row in read_rows(pg, """
            SELECT d.*, m.types, m.texts
            FROM z1.document d
            LEFT JOIN (SELECT document_id, array_agg(entity_type) AS types, array_agg(value) AS texts
                       FROM z1.entity_mention
                       WHERE document_id IS NOT NULL
                       GROUP BY document_id) m ON m.document_id = d.id"""):
        doc_id = make_id("doc", row["id"])
        text = row["full_text"]
        card = card_from_postgres(row)
        values = count_values(row["types"] or [], row["texts"] or [])

        documents.append({
            "_id": doc_id,
            **card,
            "date_raw": row["date_raw"],
            "preview": text[:500] if text is not None else None,
            "has_more_text": text is not None and len(text) > 500,
            "top_values": values[:10],
            "has_more_values": len(values) > 10,
            **copy_columns(row, ["is_photo", "has_handwriting", "has_stamps", "ocr_source", "additional_notes",
                                 "page_number", "document_number", "source_created_at", "email_fields_raw"]),
        })
        texts.append({"_id": doc_id, "text": text})
        for value in values:
            value_docs.append({"_id": value["value_id"] + "|" + doc_id, "doc_id": doc_id, **value, **card})

        if len(documents) == 1000:
            save(db, documents, texts, value_docs)
            documents, texts, value_docs = [], [], []

    save(db, documents, texts, value_docs)
    create_indexes(db, "documents")
    create_indexes(db, "value_docs")


def save(db, documents, texts, value_docs):
    if documents:
        db.documents.insert_many(documents)
        db.texts.insert_many(texts)
    if value_docs:
        db.value_docs.insert_many(value_docs)


def import_values(db):
    """Summary of every value for V3. MongoDB computes it from value_docs."""
    new_collection(db, "values")
    db.value_docs.aggregate([
        # 1. number of documents for every value + dataset + year
        {"$group": {
            "_id": {"value": "$value_id", "dataset": "$dataset", "year": {"$year": "$date"}},
            "type": {"$first": "$type"},
            "text": {"$first": "$text"},
            "docs": {"$sum": 1},
            "mentions": {"$sum": "$mentions"},
        }},
        # 2. one document for every value, all its groups are in an array
        {"$group": {
            "_id": "$_id.value",
            "type": {"$first": "$type"},
            "text": {"$first": "$text"},
            "doc_count": {"$sum": "$docs"},
            "mention_count": {"$sum": "$mentions"},
            "groups": {"$push": {"dataset": "$_id.dataset", "year": "$_id.year", "docs": "$docs"}},
        }},
        # 3. save
        {"$merge": "values"},
    ], allowDiskUse=True)


# ------------------------------------------------------------ one row -> one document

def make_chunk(row):
    return {
        "_id": make_id("chunk", row["id"]),
        "doc_id": make_id("doc", row["document_id"]),
        "chunk_index": row["chunk_index"],
        "index_missing": row["chunk_index"] is None,       # D3 shows these chunks at the end
        "content": row["content"],
        "char_start": row["char_start"],
        "char_end": row["char_end"],
        "token_count": row["token_count"],
    }


def make_mention(row):
    """Every original mention is kept, also of other types and without a document (then without value_id).
    Only the good ones are counted in value_docs."""
    value_type = normalize_type(row["entity_type"])
    text = normalize_text(row["value"])
    return {
        "_id": make_id("mention", row["id"]),
        "source_doc_id": make_id("doc", row["raw_document_id"]),
        "doc_id": make_id("doc", row["document_id"]),
        "doc_status": row["document_ref_status"],
        "type_raw": row["entity_type"],
        "text_raw": row["value"],
        "value_id": make_value_id(value_type, text) if value_type and text else None,
    }


def make_event(row):
    """The end is the last day of the event, so end_exclusive is the first day after the event."""
    start, start_status = check_day(to_mongo(row["event_date"]))
    end, end_status = check_day(to_mongo(row["event_end_date"]))
    end_exclusive = None
    if start_status != "usable":
        interval_state = "undated"
    elif end_status == "missing":
        interval_state = "valid"                           # an event for one day
        end_exclusive = start + timedelta(days=1)
    elif end_status == "usable" and end >= start:
        interval_state = "valid"
        end_exclusive = end + timedelta(days=1)
    else:
        interval_state = "invalid_interval"                # we do not repair it
    return {
        "_id": make_id("event", row["id"]),
        "headline": row["headline"],
        "type": row["event_type"],
        "start": start,
        "start_raw": str(row["event_date"]) if row["event_date"] else None,
        "end": end,
        "end_raw": str(row["event_end_date"]) if row["event_end_date"] else None,
        "end_exclusive": end_exclusive,
        "interval_state": interval_state,
        "location": row["location"],
        "narrative": row["narrative"],
        "participants": row["participants"] or [],
        "sources": row["sources"] or [],
        **copy_columns(row, ["track", "amount", "currency", "payer", "payee", "route_from", "route_to", "aircraft",
                             "time_of_day", "confidence"]),
    }


def make_transaction(row):
    day, status = check_day(to_mongo(row["transaction_date"]))
    return {
        "_id": make_id("txn", row["id"]),
        "dataset": row["dataset"],
        "date": day,
        "date_status": status,
        "month": day.strftime("%Y-%m") if day else None,   # F2 makes groups by month
        "amount": to_mongo(row["amount"]),
        "currency": row["currency"],
        "merchant": row["merchant_name"],
        "category": row["merchant_category"],
        "file_key": row["file_key"],
        "doc_id": make_id("doc", row["document_id"]),
        "doc_status": row["document_ref_status"],
        **copy_columns(row, ["transaction_date", "merchant_raw", "location", "cardholder", "description", "card_type",
                             "account_digits", "statement_date", "flight_from", "flight_to", "flight_carrier",
                             "flight_departure", "flight_ticket", "flight_passenger", "extraction_model"]),
    }


def make_communication_record(row):
    day, status = check_day(to_mongo(row["call_date"]))
    if row["call_date_status"] == "unparsed":
        status = "unparseable"                             # for example "03-15": the year is not known
    record = copy_row(row)                                 # all columns of the phone record
    record["_id"] = make_id("comm", row["id"])
    record["doc_id"] = make_id("doc", row["document_id"])
    record["doc_status"] = row["document_ref_status"]
    record["date"] = day
    record["date_status"] = status
    return record


# ------------------------------------------------------------ main program

def import_part(pg, db, part):
    if part == "documents":
        import_documents(pg, db)
        import_values(db)

    if part == "chunks":
        import_table(pg, db, "chunks", "SELECT * FROM z1.chunk", make_chunk)

    if part == "mentions":
        import_table(pg, db, "mentions", "SELECT * FROM z1.entity_mention", make_mention)

    if part == "events":
        # at most 35 participants and 29 sources, so both lists are stored inside the event
        import_table(pg, db, "events", """
            SELECT e.*,
                (SELECT json_agg(json_build_object('id', z3.make_id('evp', p.id), 'name', p.person_name,
                                                   'role', p.role) ORDER BY p.id)
                 FROM z1.event_participant p WHERE p.event_id = e.id) AS participants,
                (SELECT json_agg(json_build_object('id', z3.make_id('evs', s.id), 'file_key', s.file_key,
                                                   'doc_status', s.document_ref_status,
                                                   'doc_id', z3.make_id('doc', s.document_id)) ORDER BY s.id)
                 FROM z1.event_source s WHERE s.event_id = e.id) AS sources
            FROM z1.event e""", make_event)

    if part == "transactions":
        import_table(pg, db, "transactions", "SELECT * FROM z1.financial_transaction", make_transaction)

    if part == "communication_records":
        import_table(pg, db, "communication_records", "SELECT * FROM z1.communication_record",
                     make_communication_record)

    if part == "other":
        # layers that no operation needs: simple copies of the rows, only with our IDs
        import_table(pg, db, "persons", "SELECT z3.make_id('person', id) AS _id, * FROM z1.person", copy_row)
        import_table(pg, db, "kg_entities", "SELECT z3.make_id('kge', id) AS _id, * FROM z1.kg_entity", copy_row)
        import_table(pg, db, "kg_relationships", """
            SELECT z3.make_id('kgr', id) AS _id, z3.make_id('kge', source_id) AS from_entity,
                   z3.make_id('kge', target_id) AS to_entity, * FROM z1.kg_relationship""", copy_row)
        import_table(pg, db, "curated_docs", """
            SELECT z3.make_id('curated', id) AS _id, z3.make_id('doc', document_id) AS doc_id, *
            FROM z1.curated_doc""", copy_row)
        import_table(pg, db, "provenance_runs", "SELECT 'run:' || run_id AS _id, * FROM z1.upstream_run", copy_row)
        import_table(pg, db, "provenance_files", """
            SELECT z3.make_id('file', id) AS _id, z3.make_id('doc', document_id) AS doc_id, *
            FROM z1.upstream_file""", copy_row)


def run_import(pg, db, parts):
    # what is imported; with a new import_id the old cursors are not valid any more
    db.import_info.update_one({"_id": "import"}, {"$set": {
        "import_id": str(datetime.now()),
        "source_revision": SOURCE_REVISION,
        "schema_version": SCHEMA_VERSION,
        "unicode_version": unicodedata.unidata_version,
    }}, upsert=True)

    for part in parts:
        start = time.time()
        db.import_info.update_one({"_id": "import"}, {"$set": {f"parts.{part}": "running"}})
        import_part(pg, db, part)
        seconds = round(time.time() - start)
        db.import_info.update_one({"_id": "import"}, {"$set": {f"parts.{part}": f"done in {seconds} s"}})
        print(f"{part}: {seconds} s", flush=True)


if __name__ == "__main__":
    run_import(connect_postgres(), connect_mongo(), sys.argv[1:] or PARTS)
