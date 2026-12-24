"""Step 3: is the import complete and do all links work?

Run:  python step3_check_import.py        (about 5 minutes)
"""
from app.check import check, errors, finish
from app.common import connect_mongo, connect_postgres

# layer, number of rows in the assignment, table in PostgreSQL, collection in MongoDB
LAYERS = [
    ("documents", 1424673, "z1.document", "documents"),
    ("chunks", 2193090, "z1.chunk", "chunks"),
    ("entities", 10629198, "z1.entity_mention", "mentions"),
    ("persons", 1614, "z1.person", "persons"),
    ("kg_entities", 467, "z1.kg_entity", "kg_entities"),
    ("kg_relationships", 2198, "z1.kg_relationship", "kg_relationships"),
    ("derived_events", 3038, "z1.event", "events"),
    ("event_participants", 5751, "z1.event_participant", "events.participants"),
    ("event_sources", 21910, "z1.event_source", "events.sources"),
    ("financial_transactions", 49770, "z1.financial_transaction", "transactions"),
    ("communication_records", 128, "z1.communication_record", "communication_records"),
    ("curated_docs", 5766, "z1.curated_doc", "curated_docs"),
    ("provenance/runs", 123, "z1.upstream_run", "provenance_runs"),
    ("provenance/files", 1387775, "z1.upstream_file", "provenance_files"),
]

# known problem of the source, how to find it in PostgreSQL, collection and condition in MongoDB
PROBLEMS = [
    ("documents with an empty text", "z1.document WHERE full_text = ''", "texts", {"text": ""}),
    ("documents without a type", "z1.document WHERE document_type IS NULL", "documents", {"doc_type": None}),
    ("documents with the date status missing",
     "z3.document_card WHERE date_status = 'missing'", "documents", {"date_status": "missing"}),
    ("documents with the date status imprecise",
     "z3.document_card WHERE date_status = 'imprecise'", "documents", {"date_status": "imprecise"}),
    ("documents with the date status unparseable",
     "z3.document_card WHERE date_status = 'unparseable'", "documents", {"date_status": "unparseable"}),
    ("documents with the date status out_of_window",
     "z3.document_card WHERE date_status = 'out_of_window'", "documents", {"date_status": "out_of_window"}),
    ("mentions without a document", "z1.entity_mention WHERE document_id IS NULL", "mentions", {"doc_id": None}),
    ("mentions of types that are not supported",
     "z1.entity_mention WHERE entity_type NOT IN (SELECT entity_type FROM z3.value_map)",
     "mentions", {"value_id": None}),
    ("events without a start", "z1.event WHERE event_date IS NULL", "events", {"interval_state": "undated"}),
    ("events that end before they start", "z1.event WHERE event_end_date < event_date",
     "events", {"interval_state": "invalid_interval"}),
    ("transactions without a date", "z1.financial_transaction WHERE transaction_date IS NULL",
     "transactions", {"date": None}),
    ("transactions without an amount", "z1.financial_transaction WHERE amount IS NULL",
     "transactions", {"amount": None}),
    ("transactions without a document", "z1.financial_transaction WHERE document_id IS NULL",
     "transactions", {"doc_status": "not_found"}),
    ("phone records with a date without a year", "z1.communication_record WHERE call_date_status = 'unparsed'",
     "communication_records", {"date_status": "unparseable"}),
    ("curated docs without a document", "z1.curated_doc WHERE document_id IS NULL", "curated_docs", {"doc_id": None}),
    ("provenance files without a run", "z1.upstream_file WHERE run_id IS NULL", "provenance_files", {"run_id": None}),
]

# collection and its field with the ID of a document
LINKS = [("texts", "_id"), ("chunks", "doc_id"), ("mentions", "doc_id"), ("value_docs", "doc_id"),
         ("transactions", "doc_id"), ("communication_records", "doc_id"), ("curated_docs", "doc_id"),
         ("provenance_files", "doc_id"), ("events", "sources.doc_id")]


def count_sql(pg, table):
    return pg.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]


def count_mongo(db, collection):
    """Counts the items of the index on _id. It is much smaller than the documents."""
    return db[collection].count_documents({}, hint="_id_")


def sum_of(db, collection, expression):
    """Sum over the whole collection."""
    row = db[collection].aggregate([{"$group": {"_id": None, "n": {"$sum": expression}}}]).next()
    return row["n"]


def check_layers(db, pg):
    print("\n1) every layer has the same number of rows as the assignment says")
    for layer, rows, table, collection in LAYERS:
        if collection == "events.participants":
            in_mongo = sum_of(db, "events", {"$size": "$participants"})
        elif collection == "events.sources":
            in_mongo = sum_of(db, "events", {"$size": "$sources"})
        else:
            in_mongo = count_mongo(db, collection)
        check(f"{layer} in PostgreSQL", count_sql(pg, table), rows)
        check(f"{layer} in MongoDB", in_mongo, rows)


def check_copies(db, pg):
    print("\n2) collections that the import computed")
    pairs = count_sql(pg, "(SELECT DISTINCT document_id, value_id FROM z3.mention_value) p")
    mentions = count_sql(pg, "z3.mention_value")
    values = count_sql(pg, "(SELECT DISTINCT value_id FROM z3.mention_value) v")
    check("texts of documents", count_mongo(db, "texts"), 1424673)
    check("value_docs: pairs value + document", count_mongo(db, "value_docs"), pairs)
    check("value_docs: sum of mentions", sum_of(db, "value_docs", "$mentions"), mentions)
    check("values: number of values", count_mongo(db, "values"), values)
    check("values: sum of documents", sum_of(db, "values", "$doc_count"), pairs)
    check("values: sum of mentions", sum_of(db, "values", "$mention_count"), mentions)


def check_links(db):
    print("\n3) links to documents that do not exist")
    known = {row["_id"] for row in db.documents.find({}, {"_id": 1})}
    for collection, field in LINKS:
        steps = [{"$match": {field: {"$ne": None}}}, {"$group": {"_id": f"${field}"}}]
        if collection == "events":
            steps = [{"$unwind": "$sources"}] + steps       # one row for every source of the event
        wrong = 0
        for row in db[collection].aggregate(steps):
            if row["_id"] not in known:
                wrong += 1
        check(f"{collection}.{field}", wrong, 0)


def check_problems(db, pg):
    print("\n4) known problems of the source are kept, not repaired")
    for name, table, collection, condition in PROBLEMS:
        check(name, db[collection].count_documents(condition), count_sql(pg, table))


def print_sizes(db, pg):
    print("\n5) size in MB, and seconds that MongoDB needed to write it (inserts and indexes, since its last start)")
    print(f"{'collection':24}{'documents':>12}{'data':>10}{'on disk':>10}{'indexes':>10}{'seconds':>10}")
    total = [0, 0, 0, 0]
    for name in sorted(db.list_collection_names()):
        stats = db.command("collStats", name)
        times = db[name].aggregate([{"$collStats": {"latencyStats": {}}}]).next()["latencyStats"]
        row = [stats["size"] / 1e6, stats["storageSize"] / 1e6, stats["totalIndexSize"] / 1e6,
               (times["writes"]["latency"] + times["commands"]["latency"]) / 1e6]
        total = [total[i] + row[i] for i in range(4)]
        print(f"{name:24}{stats['count']:>12}{row[0]:>10.1f}{row[1]:>10.1f}{row[2]:>10.1f}{row[3]:>10.1f}")
    print(f"{'MongoDB together':36}{total[0]:>10.1f}{total[1]:>10.1f}{total[2]:>10.1f}{total[3]:>10.1f}")
    for schema, note in [("z1", "tables from Z1"), ("z3", "helper tables for SQL")]:
        size = pg.execute("""SELECT sum(pg_table_size(c.oid)) / 1e6 AS tables, sum(pg_indexes_size(c.oid)) / 1e6 AS indexes
                             FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                             WHERE n.nspname = %s AND c.relkind = 'r'""", [schema]).fetchone()
        print(f"{'PostgreSQL ' + schema + ', ' + note:46}{size['tables']:>10.1f}{size['indexes']:>10.1f}")


def main():
    db = connect_mongo()
    pg = connect_postgres()

    info = db.import_info.find_one({"_id": "import"})
    print("snapshot:", info["source_revision"], " schema version:", info["schema_version"])
    for part, state in info["parts"].items():
        print(f"   {part}: {state}")
        if state == "running":
            errors.append(f"{part} is not finished")

    check_layers(db, pg)
    check_copies(db, pg)
    check_links(db)
    check_problems(db, pg)
    print_sizes(db, pg)
    print()
    finish()


if __name__ == "__main__":
    main()
