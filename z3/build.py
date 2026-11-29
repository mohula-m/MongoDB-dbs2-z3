"""Build of the Z3 MongoDB model from the Z1 PostgreSQL database (docs/checkpoint.md).

Batch and safely repeatable: the working database is dropped and rebuilt from scratch.
Every step reads Z1 with a server-side cursor (a batch at a time, never a whole table in memory)
and writes with insert_many. Derived collections (values, top_values) are computed inside MongoDB
from value_docs, with the same pipelines that a later repair of one value / one document uses.
The run is recorded in 'build_meta' (snapshot, schema version, Unicode version, state, times, counts).

Run:  venv\\Scripts\\python.exe -m z3.build        (asks nothing, rebuilds the database named in MONGO_DB)
"""
import itertools
import time
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from bson.decimal128 import Decimal128
from psycopg.rows import dict_row

from z3 import schema
from z3.config import SOURCE_REPO, SOURCE_REVISION, mongo_client, mongo_db, pg_connect
from z3.dates import MISSING, UNPARSEABLE, USABLE, classify_document_date, classify_iso_day, to_bson
from z3.ids import VALUE_ID_HEX, source_id, value_id
from z3.money import to_decimal128
from z3.normalize import UNICODE_VERSION, is_supported_type, normalize_text, normalize_value_type

BATCH = 10_000              # rows per insert_many
PREVIEW_CHARS = 500         # D2 preview, Unicode code points
TEXT_PART_CHARS = 1_000_000  # one doc_texts part: <= 4 MB UTF-8, far below the 16 MiB limit


# ======================================================================= small helpers
_cursor_names = itertools.count()


def read(pg, sql, itersize=BATCH):
    """Rows of a query as dicts, streamed with a server-side cursor."""
    with pg.cursor(name=f"z3_read_{next(_cursor_names)}", row_factory=dict_row) as cur:
        cur.itersize = itersize
        cur.execute(sql)
        yield from cur
    pg.commit()                                  # end the read-only transaction


def fetch_all(pg, sql):
    """Small tables only (events, participants, ...)."""
    with pg.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(sql).fetchall()
    pg.commit()
    return rows


def insert(collection, docs, batch=BATCH):
    """insert_many in batches; returns the number of inserted documents."""
    count = 0
    for chunk in itertools.batched(docs, batch):
        collection.insert_many(chunk, ordered=False)
        count += len(chunk)
    return count


def ref(namespace, number):
    """Source id -> logical id, NULL stays None."""
    return None if number is None else source_id(namespace, number)


def iso_date(day, status_of=classify_iso_day):
    """Z1 ISO day (events, transactions) -> {raw, value, status}. Z1 accepted only exact ISO days
    in these columns (rule R-isodate), so the original text is the ISO form of the stored day."""
    usable, status = status_of(day)
    return {"raw": None if day is None else day.isoformat(), "value": to_bson(usable), "status": status}


def doc_card(r):
    """The card fields shared by D1, D2 and V2 (documents and the copy in value_docs)."""
    day, status = classify_document_date(r["date_raw"], r["date_from"], r["date_to"],
                                         r["date_precision"], r["date_status"])
    return {"file_key": r["file_key"], "dataset": r["dataset"],
            "doc_type": {"raw": r["document_type"], "norm": normalize_text(r["document_type"])},
            "date": {"raw": r["date_raw"], "value": to_bson(day), "status": status}}


CARD_COLUMNS = ("d.file_key, d.dataset, d.document_type, d.date_raw, d.date_from, d.date_to, "
                "d.date_precision, d.date_status")


def bson_value(value):
    """PostgreSQL value -> BSON value for the simple reference copies."""
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):                 # a day (datetime is checked first, it is a subclass)
        return to_bson(value)
    if isinstance(value, Decimal):
        return Decimal128(value)
    return value


def copy_rows(pg, collection, sql, make_id, refs=None):
    """Simple reference copy: one document per source row, all columns kept.
    refs = {column: (new field, namespace)} turns a source id column into a logical id."""
    refs = refs or {}

    def docs():
        for r in read(pg, sql):
            doc = {"_id": make_id(r)}
            for column, value in r.items():
                if column in refs:
                    field, namespace = refs[column]
                    doc[field] = ref(namespace, value)
                elif column != "id":
                    doc[column] = bson_value(value)
            yield doc

    return {collection.name: insert(collection, docs())}


# ======================================================================= steps
def build_source_files(pg, db):
    """Z1 source files (57 Parquet shards) for traceability: source_file_id in every copy points here."""
    return copy_rows(pg, db.source_files, "SELECT * FROM z1.source_file ORDER BY id", lambda r: r["id"])


def build_pg_helpers(pg, db):
    """Helper tables in PostgreSQL schema z3ref (not part of z1): the Z3 normalization results.
    PostgreSQL has no Unicode casefold, so the SQL checks read the same texts and value IDs from here.
    value_map has one row per distinct source (entity_type, value) that makes a value."""
    seen = {}                                    # value_id -> (type, text): collision check
    counts = {"raw_pairs": 0, "mapped_pairs": 0}
    with pg_connect() as w, w.cursor() as cur:   # ONE transaction for all helper tables
        cur.execute("""
            DROP SCHEMA IF EXISTS z3ref CASCADE;
            CREATE SCHEMA z3ref;
            CREATE TABLE z3ref.rule (name text PRIMARY KEY, value text NOT NULL);
            CREATE TABLE z3ref.value_map (entity_type text NOT NULL, value text NOT NULL,
                value_type text NOT NULL, value_norm text NOT NULL, value_id text NOT NULL);
            CREATE TABLE z3ref.doc_type_map (document_type text PRIMARY KEY, doc_type_norm text);""")
        cur.executemany("INSERT INTO z3ref.rule VALUES (%s, %s)",
                        [("unicode_version", UNICODE_VERSION), ("value_id_hex", str(VALUE_ID_HEX)),
                         ("source_revision", SOURCE_REVISION)])
        with cur.copy("COPY z3ref.value_map FROM STDIN") as copy:
            for r in read(pg, "SELECT DISTINCT entity_type, value FROM z1.entity_mention"):
                counts["raw_pairs"] += 1
                value_type = normalize_value_type(r["entity_type"])
                text = normalize_text(r["value"]) if is_supported_type(value_type) else None
                if text is None:
                    continue                     # other type or empty text: no value
                vid = value_id(value_type, text)
                other = seen.setdefault(vid, (value_type, text))
                if other != (value_type, text):
                    raise ValueError(f"value id collision {vid}: {other!r} vs {(value_type, text)!r} "
                                     f"- raise VALUE_ID_HEX in z3/ids.py")
                copy.write_row((r["entity_type"], r["value"], value_type, text, vid))
                counts["mapped_pairs"] += 1
        types = [r["document_type"] for r in read(pg, "SELECT DISTINCT document_type FROM z1.document "
                                                      "WHERE document_type IS NOT NULL")]
        cur.executemany("INSERT INTO z3ref.doc_type_map VALUES (%s, %s)",
                        [(t, normalize_text(t)) for t in types])
        cur.execute("ANALYZE z3ref.value_map")
    counts["values"] = len(seen)
    counts["document_types"] = len(types)
    return counts


def build_documents(pg, db):
    """documents (card + 500-code-point preview) and doc_texts (full text in parts)."""
    counts = {"documents": 0, "doc_texts": 0, "empty_texts": 0, "multi_part_texts": 0}
    sql = f"""SELECT d.id, {CARD_COLUMNS}, d.full_text, d.is_photo, d.has_handwriting, d.has_stamps,
                     d.ocr_source, d.additional_notes, d.page_number, d.document_number, d.source_created_at,
                     d.email_fields_raw, d.email_fields_status, d.source_file_id
              FROM z1.document d ORDER BY d.id"""
    docs, texts = [], []

    def flush():
        if docs:
            db.documents.insert_many(docs, ordered=False)
        if texts:
            db.doc_texts.insert_many(texts, ordered=False)
        counts["documents"] += len(docs)
        counts["doc_texts"] += len(texts)
        docs.clear()
        texts.clear()

    for r in read(pg, sql, itersize=1000):
        doc_id = source_id("doc", r["id"])
        text = r["full_text"]
        parts = [text[i:i + TEXT_PART_CHARS] for i in range(0, len(text), TEXT_PART_CHARS)]
        counts["empty_texts"] += not text
        counts["multi_part_texts"] += len(parts) > 1
        card = doc_card(r)
        card["date"].update({                    # the Z1 parse result, kept for the SQL checks / report
"z1_from": to_bson(r["date_from"]), "z1_to": to_bson(r["date_to"]),
                             "z1_precision": r["date_precision"], "z1_status": r["date_status"]})
        docs.append({
            "_id": doc_id, **card,
            "text_chars": len(text), "text_parts": len(parts),
            "preview": text[:PREVIEW_CHARS], "has_more_text": len(text) > PREVIEW_CHARS,
            "top_values": [], "top_values_has_more": False,      # filled by build_top_values
            "is_photo": r["is_photo"], "has_handwriting": r["has_handwriting"], "has_stamps": r["has_stamps"],
            "ocr_source": r["ocr_source"], "additional_notes": r["additional_notes"],
            "page_number": r["page_number"], "document_number": r["document_number"],
            "source_created_at": r["source_created_at"],
            "email_fields_raw": r["email_fields_raw"], "email_fields_status": r["email_fields_status"],
            "source_file_id": r["source_file_id"]})
        texts.extend({"_id": f"{doc_id}:{n:04d}", "doc_id": doc_id, "part": n, "text": part}
                     for n, part in enumerate(parts))
        if len(docs) >= 1000:
            flush()
    flush()
    return counts


def build_chunks(pg, db):
    def docs():
        for r in read(pg, "SELECT * FROM z1.chunk"):
            yield {"_id": source_id("chunk", r["id"]), "doc_id": source_id("doc", r["document_id"]),
                   "chunk_index": r["chunk_index"], "index_missing": r["chunk_index"] is None,
                   "content": r["content"], "char_start": r["char_start"], "char_end": r["char_end"],
                   "token_count": r["token_count"], "source_file_id": r["source_file_id"]}
    return {"chunks": insert(db.chunks, docs())}


def build_mentions(pg, db):
    """Every source mention, all types. linked = it is part of a confirmed value-document pair."""
    counts = {"mentions": 0, "linked": 0, "value_but_unresolved_doc": 0, "no_value": 0}
    sql = """SELECT m.id, m.raw_document_id, m.document_id, m.document_ref_status, m.entity_type, m.value,
                    m.source_file_id, vm.value_id
             FROM z1.entity_mention m
             LEFT JOIN z3ref.value_map vm ON vm.entity_type = m.entity_type AND vm.value = m.value"""

    def docs():
        for r in read(pg, sql):
            linked = r["value_id"] is not None and r["document_id"] is not None
            counts["linked"] += linked
            counts["value_but_unresolved_doc"] += r["value_id"] is not None and not linked
            counts["no_value"] += r["value_id"] is None
            yield {"_id": source_id("mention", r["id"]), "raw_doc_id": source_id("doc", r["raw_document_id"]),
                   "doc_id": ref("doc", r["document_id"]), "doc_ref_status": r["document_ref_status"],
                   "type_raw": r["entity_type"], "value_raw": r["value"], "value_id": r["value_id"],
                   "linked": linked, "source_file_id": r["source_file_id"]}

    counts["mentions"] = insert(db.mentions, docs())
    return counts


def build_value_docs(pg, db):
    """One document per (value, document) with the mention count and a copy of the D1 card."""
    pg.execute("SET work_mem = '256MB'")
    sql = f"""SELECT p.value_id, p.value_type, p.value_norm, p.document_id, p.mentions, {CARD_COLUMNS}
              FROM (SELECT vm.value_id, vm.value_type, vm.value_norm, m.document_id, count(*) AS mentions
                    FROM z1.entity_mention m
                    JOIN z3ref.value_map vm ON vm.entity_type = m.entity_type AND vm.value = m.value
                    WHERE m.document_id IS NOT NULL
                    GROUP BY 1, 2, 3, 4) p
              JOIN z1.document d ON d.id = p.document_id"""

    def docs():
        for r in read(pg, sql):
            doc_id = source_id("doc", r["document_id"])
            card = doc_card(r)
            yield {"_id": f"{r['value_id']}|{doc_id}", "value_id": r["value_id"], "doc_id": doc_id,
                   "type": r["value_type"], "text": r["value_norm"], "mentions": r["mentions"],
                   "file_key": card["file_key"], "dataset": card["dataset"], "doc_type": card["doc_type"],
                   "date": card["date"]["value"], "date_status": card["date"]["status"]}

    return {"value_docs": insert(db.value_docs, docs())}


def values_pipeline(match=None):
    """value_docs -> values (V3 summary). With match={"value_id": ...} it repairs single values."""
    return ([{"$match": match}] if match else []) + [
        {"$group": {"_id": {"value_id": "$value_id", "dataset": "$dataset", "year": {"$year": "$date"}},
                    "type": {"$first": "$type"}, "text": {"$first": "$text"},
                    "docs": {"$sum": 1}, "mentions": {"$sum": "$mentions"}}},
        {"$group": {"_id": "$_id.value_id", "type": {"$first": "$type"}, "text": {"$first": "$text"},
                    "doc_count": {"$sum": "$docs"}, "mention_count": {"$sum": "$mentions"},
                    "groups": {"$push": {"dataset": "$_id.dataset", "year": "$_id.year", "docs": "$docs",
                                         "no_year": {"$eq": ["$_id.year", None]}}}}},
        # order: dataset asc, year asc, unknown year (null) last
        {"$set": {"groups": {"$map": {
            "input": {"$sortArray": {"input": "$groups", "sortBy": {"dataset": 1, "no_year": 1, "year": 1}}},
            "as": "g", "in": {"dataset": "$$g.dataset", "year": "$$g.year", "docs": "$$g.docs"}}}}},
        {"$merge": {"into": "values", "whenMatched": "replace", "whenNotMatched": "insert"}},
    ]


def top_values_pipeline(match=None):
    """value_docs -> documents.top_values (D2 preview = first page of V1: mentions desc, value_id asc)."""
    return ([{"$match": match}] if match else []) + [
        {"$group": {"_id": "$doc_id", "top": {"$topN": {
            "n": 11, "sortBy": {"mentions": -1, "value_id": 1},
            "output": {"value_id": "$value_id", "type": "$type", "text": "$text", "mentions": "$mentions"}}}}},
        {"$project": {"top_values": {"$slice": ["$top", 10]},
                      "top_values_has_more": {"$gt": [{"$size": "$top"}, 10]}}},
        {"$merge": {"into": "documents", "on": "_id", "whenMatched": "merge", "whenNotMatched": "fail"}},
    ]


def build_values(pg, db):
    db.value_docs.aggregate(values_pipeline(), allowDiskUse=True)
    return {"values": db.values.estimated_document_count()}


def build_top_values(pg, db):
    db.value_docs.aggregate(top_values_pipeline(), allowDiskUse=True)
    return {"documents_with_values": db.documents.count_documents({"top_values.0": {"$exists": True}}),
            "documents_with_more_than_10": db.documents.count_documents({"top_values_has_more": True})}


def event_interval(start, end):
    """K1 rules: end = last included day, a missing end = one-day event.
    -> (interval state, end_exclusive or None)"""
    if start["status"] != USABLE:
        return "undated", None
    first = start["value"]
    if end["status"] == MISSING:
        return "valid", first + timedelta(days=1)
    if end["status"] != USABLE or end["value"] < first:
        return "invalid", None                   # not repaired, only kept out of the range mode
    return "valid", end["value"] + timedelta(days=1)


def build_events(pg, db):
    """Events with embedded participants (<= 35) and sources (<= 29), both in source id order."""
    participants, sources = {}, {}
    for p in fetch_all(pg, "SELECT * FROM z1.event_participant ORDER BY id"):
        participants.setdefault(p["event_id"], []).append({
            "id": source_id("evp", p["id"]), "name": p["person_name"], "role": p["role"],
            "person_id": ref("person", p["person_id"]), "person_match_status": p["person_match_status"]})
    for s in fetch_all(pg, "SELECT * FROM z1.event_source ORDER BY id"):
        sources.setdefault(s["event_id"], []).append({
            "id": source_id("evs", s["id"]), "file_key": s["file_key"],
            "doc_ref_status": s["document_ref_status"], "doc_id": ref("doc", s["document_id"])})

    def docs():
        for e in fetch_all(pg, "SELECT * FROM z1.event ORDER BY id"):
            start, end = iso_date(e["event_date"]), iso_date(e["event_end_date"])
            interval, end_exclusive = event_interval(start, end)
            yield {"_id": source_id("event", e["id"]), "type": e["event_type"], "track": e["track"],
                   "headline": e["headline"], "start": start, "end": end,
                   "interval": interval, "end_exclusive": end_exclusive, "location": e["location"],
                   "amount": to_decimal128(e["amount"]), "currency": e["currency"],
                   "payer": e["payer"], "payee": e["payee"], "route_from": e["route_from"], "route_to": e["route_to"],
                   "aircraft": e["aircraft"], "time_of_day": e["time_of_day"], "confidence": e["confidence"],
                   "narrative": e["narrative"],
                   "participants": participants.get(e["id"], []), "sources": sources.get(e["id"], []),
                   "source_file_id": e["source_file_id"]}

    return {"events": insert(db.events, docs()),
            "participants": sum(map(len, participants.values())), "sources": sum(map(len, sources.values()))}


def transaction_doc(t):
    """One Z1 financial_transaction row -> one MongoDB transaction document (build and recovery)."""
    day = iso_date(t["transaction_date"])
    return {"_id": source_id("txn", t["id"]), "file_key": t["file_key"],
            "doc_id": ref("doc", t["document_id"]), "doc_ref_status": t["document_ref_status"],
            "dataset": t["dataset"], "date": day,
            "month": day["value"].strftime("%Y-%m") if day["value"] else None,
            "amount": to_decimal128(t["amount"]), "currency": t["currency"],
            "merchant": t["merchant_name"], "merchant_raw": t["merchant_raw"],
            "category": t["merchant_category"], "location": t["location"], "cardholder": t["cardholder"],
            "description": t["description"], "card_type": t["card_type"],
            "account_digits": t["account_digits"], "statement_date": to_bson(t["statement_date"]),
            "flight_from": t["flight_from"], "flight_to": t["flight_to"],
            "flight_carrier": t["flight_carrier"], "flight_departure": t["flight_departure"],
            "flight_ticket": t["flight_ticket"], "flight_passenger": t["flight_passenger"],
            "extraction_model": t["extraction_model"], "source_file_id": t["source_file_id"]}


def build_transactions(pg, db):
    rows = read(pg, "SELECT * FROM z1.financial_transaction")
    return {"transactions": insert(db.transactions, (transaction_doc(t) for t in rows))}


def build_communication_records(pg, db):
    """Phone records with the document link, their own call date and their type fields."""
    def docs():
        for c in read(pg, "SELECT * FROM z1.communication_record ORDER BY id"):
            if c["call_date_status"] == "parsed":
                call_date = iso_date(c["call_date"])
            else:                                # 'missing' or 'unparsed' (e.g. '03-15' without a year)
                status = MISSING if c["call_date_status"] == "missing" else UNPARSEABLE
                call_date = {"raw": c["call_date_raw"], "value": None, "status": status}
            call_date["raw"] = c["call_date_raw"]
            doc = {"_id": source_id("comm", c["id"]), "doc_id": ref("doc", c["document_id"]),
                   "doc_ref_status": c["document_ref_status"], "call_date": call_date}
            for column, value in c.items():
                if column not in ("id", "document_id", "document_ref_status", "call_date_raw", "call_date",
                                  "call_date_status"):
                    doc[column] = bson_value(value)
            yield doc
    return {"communication_records": insert(db.communication_records, docs())}


def build_references(pg, db):
    """Layers that no operation reads: simple reference copies with logical ids."""
    counts = {}
    counts |= copy_rows(pg, db.persons, "SELECT * FROM z1.person", lambda r: source_id("person", r["id"]))
    counts |= copy_rows(pg, db.kg_entities, "SELECT * FROM z1.kg_entity", lambda r: source_id("kge", r["id"]))
    counts |= copy_rows(pg, db.kg_relationships, "SELECT * FROM z1.kg_relationship",
                        lambda r: source_id("kgr", r["id"]),
                        {"source_id": ("source", "kge"), "target_id": ("target", "kge")})
    counts |= copy_rows(pg, db.curated_docs, "SELECT * FROM z1.curated_doc", lambda r: source_id("curated", r["id"]),
                        {"document_id": ("doc_id", "doc")})
    counts |= copy_rows(pg, db.provenance_runs, "SELECT * FROM z1.upstream_run", lambda r: f"run:{r['run_id']}")
    # provenance/files has no source id: Z1 numbered the rows, the source identity is (source_file_id, source_row)
    counts |= copy_rows(pg, db.provenance_files, "SELECT * FROM z1.upstream_file", lambda r: source_id("file", r["id"]),
                        {"document_id": ("doc_id", "doc")})
    return counts


STEPS = [
    ("source_files", build_source_files),
    ("pg_helpers", build_pg_helpers),
    ("documents", build_documents),
    ("chunks", build_chunks),
    ("mentions", build_mentions),
    ("value_docs", build_value_docs),
    ("values", build_values),
    ("top_values", build_top_values),
    ("events", build_events),
    ("transactions", build_transactions),
    ("communication_records", build_communication_records),
    ("references", build_references),
]


def main():
    client = mongo_client()
    db = mongo_db(client)
    client.drop_database(db.name)                       # explicit rebuild of our own working DB
    meta = db.build_meta
    meta.insert_one({"_id": "current", "source_repo": SOURCE_REPO, "source_revision": SOURCE_REVISION,
                     "schema_version": schema.SCHEMA_VERSION, "unicode_version": UNICODE_VERSION,
                     "value_id_hex": VALUE_ID_HEX, "state": "running",
                     "started_at": datetime.now(timezone.utc), "steps": []})
    started = time.perf_counter()
    try:
        schema.create_collections(db)
        with pg_connect() as pg:
            for name, step in STEPS:
                t0 = time.perf_counter()
                counts = step(pg, db)
                seconds = round(time.perf_counter() - t0, 1)
                meta.update_one({"_id": "current"},
                                {"$push": {"steps": {"name": name, "seconds": seconds, "counts": counts}}})
                print(f"{name:22} {seconds:8.1f} s  {counts}", flush=True)
        t0 = time.perf_counter()
        schema.create_indexes(db)
        index_seconds = round(time.perf_counter() - t0, 1)
        print(f"{'indexes':22} {index_seconds:8.1f} s", flush=True)
        meta.update_one({"_id": "current"}, {"$set": {
            "index_seconds": index_seconds, "total_seconds": round(time.perf_counter() - started, 1),
            "state": "done", "finished_at": datetime.now(timezone.utc)}})
        print(f"done in {(time.perf_counter() - started) / 60:.1f} min")
    except BaseException as error:                      # also Ctrl+C
        meta.update_one({"_id": "current"}, {"$set": {"state": "failed", "error": repr(error),
                                                      "finished_at": datetime.now(timezone.utc)}})
        raise


if __name__ == "__main__":
    main()
