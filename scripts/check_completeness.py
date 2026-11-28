"""Completeness and reference check of the built MongoDB model against Z1 (section 7 of the assignment).

1. Every one of the 14 layers: source rows (assignment table) = rows in Z1 = items in MongoDB.
2. Derived collections agree with their source (text parts, value-document pairs, mention counts).
3. Every resolved document reference in MongoDB points to an existing document.

Run:  venv\\Scripts\\python.exe scripts\\check_completeness.py      (exit code 1 if anything differs)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from z3.config import mongo_db, pg_connect  # noqa: E402

# layer -> (source rows from the assignment, Z1 table, how MongoDB counts it)
LAYERS = {
    "documents":              (1_424_673, "z1.document", ("documents", None)),
    "chunks":                 (2_193_090, "z1.chunk", ("chunks", None)),
    "entities":               (10_629_198, "z1.entity_mention", ("mentions", None)),
    "persons":                (1_614, "z1.person", ("persons", None)),
    "kg_entities":            (467, "z1.kg_entity", ("kg_entities", None)),
    "kg_relationships":       (2_198, "z1.kg_relationship", ("kg_relationships", None)),
    "derived_events":         (3_038, "z1.event", ("events", None)),
    "event_participants":     (5_751, "z1.event_participant", ("events", "participants")),
    "event_sources":          (21_910, "z1.event_source", ("events", "sources")),
    "financial_transactions": (49_770, "z1.financial_transaction", ("transactions", None)),
    "communication_records":  (128, "z1.communication_record", ("communication_records", None)),
    "curated_docs":           (5_766, "z1.curated_doc", ("curated_docs", None)),
    "provenance/runs":        (123, "z1.upstream_run", ("provenance_runs", None)),
    "provenance/files":       (1_387_775, "z1.upstream_file", ("provenance_files", None)),
}

# collection -> field with a document reference (logical id or null)
DOC_REFERENCES = {
    "doc_texts": "doc_id", "chunks": "doc_id", "mentions": "doc_id", "value_docs": "doc_id",
    "events": "sources.doc_id", "transactions": "doc_id", "communication_records": "doc_id",
    "curated_docs": "doc_id", "provenance_files": "doc_id",
}

problems = []


def check(name, *numbers):
    ok = len(set(numbers)) == 1
    if not ok:
        problems.append(name)
    print(f"  {'OK ' if ok else 'BAD'} {name:28} " + "  ".join(f"{n:>12,}" for n in numbers))


def mongo_count(db, collection, array):
    if array is None:
        return db[collection].count_documents({})
    rows = list(db[collection].aggregate([{"$group": {"_id": None, "n": {"$sum": {"$size": f"${array}"}}}}]))
    return rows[0]["n"] if rows else 0


def main():
    db = mongo_db()
    meta = db.build_meta.find_one({"_id": "current"})
    print(f"build: state={meta['state']}, revision={meta['source_revision'][:12]}…, "
          f"schema={meta['schema_version']}, unicode={meta['unicode_version']}")
    if meta["state"] != "done":
        problems.append("build not done")

    with pg_connect() as pg:
        q = lambda sql: pg.execute(sql).fetchone()[0]       # noqa: E731
        # the Z1 container has the Docker default /dev/shm of 64 MB, too small for parallel hash joins
        pg.execute("SET max_parallel_workers_per_gather = 0")

        print("\n1) layers                            source         Z1      MongoDB")
        for layer, (source_rows, table, (collection, array)) in LAYERS.items():
            check(layer, source_rows, q(f"SELECT count(*) FROM {table}"), mongo_count(db, collection, array))
        check("shards (source files)", 57, q("SELECT count(*) FROM z1.source_file"),
              db.source_files.count_documents({}))
        check("quarantined rows in Z1", 0, q("SELECT count(*) FROM z1.quarantine"))

        print("\n2) derived collections")
        parts = list(db.documents.aggregate([{"$group": {"_id": None, "n": {"$sum": "$text_parts"}}}]))[0]["n"]
        check("text parts", parts, db.doc_texts.count_documents({}))
        check("non-empty texts", q("SELECT count(*) FROM z1.document WHERE full_text <> ''"),
              db.doc_texts.count_documents({"part": 0}))          # unique (doc_id, part): one per text
        pairs, values = pg.execute("""
            SELECT count(*), count(DISTINCT value_id)
            FROM (SELECT DISTINCT vm.value_id, m.document_id FROM z1.entity_mention m
                  JOIN z3ref.value_map vm ON vm.entity_type = m.entity_type AND vm.value = m.value
                  WHERE m.document_id IS NOT NULL) p""").fetchone()
        check("value-document pairs", pairs, db.value_docs.estimated_document_count())
        linked = list(db.value_docs.aggregate([{"$group": {"_id": None, "n": {"$sum": "$mentions"}}}]))[0]["n"]
        check("linked mentions", linked, db.mentions.count_documents({"linked": True}))
        check("values", values,
              db.values.estimated_document_count())

    print("\n3) document references (resolved ones must exist)")
    documents = {d["_id"] for d in db.documents.find({}, {"_id": 1})}     # 1.4 M ids, distinct() is too big
    for collection, field in DOC_REFERENCES.items():
        pipeline = ([{"$unwind": "$sources"}] if field.startswith("sources.") else []) + [
            {"$match": {field: {"$ne": None}}}, {"$group": {"_id": f"${field}"}}]
        referenced = {r["_id"] for r in db[collection].aggregate(pipeline, allowDiskUse=True)}
        check(f"{collection}.{field} missing", 0, len(referenced - documents))

    print("\nRESULT:", "all checks passed" if not problems else f"{len(problems)} problem(s): {problems}")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
