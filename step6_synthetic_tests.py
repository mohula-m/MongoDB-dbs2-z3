"""Step 6: tests with invented data and recovery after a fix of the source (chapter 9).

The real data do not contain every case, for example an event that ends before it starts.
So we create a small test database z3_test in PostgreSQL and in MongoDB. It has the same tables
as Z1, but only the invented rows from sql/test_data.sql. They go through the same import and
the same operations as the real data. The expected answers are written here by hand.
At the end both test databases are deleted. The real data are not changed.

Run:  python step6_synthetic_tests.py
"""
import subprocess
from pathlib import Path

from pymongo.errors import WriteError

from app.check import check, finish
from app.common import connect_mongo, connect_postgres, make_value_id, normalize_text
from run import run_operation
from step1_prepare_postgres import prepare_values
from step2_import import run_import
from step5_compare_with_sql import read_all_pages

TEST = "z3_test"
DOC_1 = "doc:00000000000000000001"
DOC_2 = "doc:00000000000000000002"
EVENT_1 = "event:00000000000000000001"
TXN_1 = "txn:00000000000000000001"
ALICE = make_value_id("person", "alice smith")


def in_postgres_container(command):
    subprocess.run(["docker", "exec", "dbs2-postgres", "sh", "-c", command], check=True, stdout=subprocess.DEVNULL)


def create_test_databases():
    # the same empty tables as in Z1, then the invented rows
    in_postgres_container(f"dropdb -U postgres --if-exists {TEST} && createdb -U postgres {TEST} && "
                          f"pg_dump -U postgres --schema-only dbs2_p1 | psql -U postgres -q {TEST}")
    db = connect_mongo(TEST)
    db.client.drop_database(TEST)
    pg = connect_postgres(TEST)
    pg.execute(Path("sql/test_data.sql").read_text(encoding="utf-8"))
    prepare_values(pg)
    run_import(pg, db, ["documents", "chunks", "mentions", "events", "transactions"])
    return db, pg


def numbers(items, field):
    """["doc:00000000000000000008", ...] -> [8, ...], so the expected answers are short."""
    return [int(item[field].split(":")[1]) for item in items]


# ------------------------------------------------------------ tests

def test_normalization():
    check("all rules together", normalize_text("  Ａlice\x00 \n STRAßE "), "alice strasse")
    check("nothing left", normalize_text(" \t "), None)


def test_documents(db):
    check("D1 order: newest first, the same day by ID, without a date last",
          numbers(run_operation(db, "d1")["items"], "doc_id"), [8, 1, 2, 7, 3, 4, 5, 6])
    check("D1 the type is normalized",
          numbers(run_operation(db, "d1", doc_type="letter ")["items"], "doc_id"), [1, 2])
    check("D1 the first day of the period belongs to it",
          numbers(run_operation(db, "d1", date_from="2005-03-10", date_to="2005-03-11")["items"], "doc_id"), [1, 2])
    check("D1 the last day of the period does not",
          numbers(run_operation(db, "d1", date_from="2005-03-09", date_to="2005-03-10")["items"], "doc_id"), [])
    check("date states", [db.documents.find_one({"file_key": f"{n}.pdf"})["date_status"] for n in range(1, 9)],
          ["usable", "usable", "imprecise", "missing", "unparseable", "out_of_window", "usable", "usable"])

    detail = run_operation(db, "d2", doc_id=DOC_1)
    check("D2 501 characters: there is more text", [len(detail["preview"]), detail["has_more_text"]], [500, True])
    check("D2 events", numbers(detail["events"]["items"], "event_id"), [2, 5])
    check("D2 500 characters: no more text", run_operation(db, "d2", doc_id=DOC_2)["has_more_text"], False)
    check("D3 the chunk without an index is last",
          [chunk["chunk_index"] for chunk in read_all_pages(db, "d3", {"doc_id": DOC_1})],
          [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, None])


def test_values(db):
    values = run_operation(db, "v1", doc_id=DOC_1)["items"]
    check("V1 the same name written in 4 ways is one value",
          [[value["type"], value["text"], value["mentions"]] for value in values],
          [["person", "alice smith", 3], ["location", "strasse", 2], ["organization", "alice smith", 1]])

    detail = run_operation(db, "d2", doc_id=DOC_2)["values"]
    rest = read_all_pages(db, "v1", {"doc_id": DOC_2}, cursor=detail["next_cursor"])
    ids = [value["value_id"] for value in detail["items"] + rest]
    check("D2 and then V1: 35 values, nothing is missing or twice", ids, sorted(set(ids)))
    check("D2 and then V1: number of values", len(ids), 35)

    check("V2 documents of alice", numbers(run_operation(db, "v2", value_id=ALICE)["items"], "doc_id"), [8, 1, 3, 4])
    summary = run_operation(db, "v3", value_id=ALICE)
    check("V3 counts", [summary["doc_count"], summary["mention_count"]], [4, 6])
    check("V3 groups", summary["groups"], [{"dataset": "SetA", "year": 2005, "docs": 1},
                                           {"dataset": "SetA", "year": 2026, "docs": 1},
                                           {"dataset": "SetB", "year": None, "docs": 2}])


def test_events(db):
    def events(date_from, date_to):
        answer = run_operation(db, "k1", mode="range", date_from=date_from, date_to=date_to)
        return numbers(answer["items"], "event_id")

    check("K1 the last day of a long event", events("2005-03-10", "2005-03-11"), [2, 1])
    check("K1 the day after", events("2005-03-11", "2005-03-12"), [5])
    check("K1 the day before", events("2005-03-07", "2005-03-08"), [])
    check("K1 undated", numbers(run_operation(db, "k1", mode="undated")["items"], "event_id"), [4])
    check("K1 invalid", numbers(run_operation(db, "k1", mode="invalid_interval")["items"], "event_id"), [3, 6])

    participants = read_all_pages(db, "k2", {"event_id": EVENT_1}, "participants", "participants_cursor")
    sources = read_all_pages(db, "k2", {"event_id": EVENT_1}, "sources", "sources_cursor")
    check("K2 21 participants on two pages", numbers(participants, "id"), list(range(1, 22)))
    check("K2 25 sources on two pages", numbers(sources, "id"), list(range(1, 26)))
    check("K2 sources without a document stay visible", [source["doc_id"] for source in sources], [None] * 25)


def f2_groups(db):
    groups = run_operation(db, "f2")["groups"]
    return [list(group.values()) for group in groups]


def test_transactions(db):
    check("F1 order", numbers(run_operation(db, "f1")["items"], "txn_id"), [5, 2, 4, 3, 1, 7, 8, 6])
    # dataset, month, currency, category, count, known amounts, missing amounts, sum
    check("F2 groups", f2_groups(db), [
        ["SetA", "2005-03", "EUR", "food", 1, 1, 0, "1.00"],
        ["SetA", "2005-03", "USD", "food", 4, 3, 1, "0.00"],         # exact, no float error
        ["SetA", "2005-04", "USD", "food", 1, 0, 1, None],           # no amount is known: null, not zero
        ["SetB", None, "USD", None, 1, 1, 0, "0.00"],
        [None, "2005-03", "EUR", "food", 1, 1, 0, "5.00"],
    ])


def test_rules(db):
    """MongoDB itself must refuse wrong documents.
    Error 121 = the document does not match the validator, error 11000 = the ID or a unique field already exists."""
    new_doc = {"_id": "doc:" + "9" * 20, "file_key": "new.pdf"}
    new_txn = {"_id": "txn:" + "9" * 20}
    for name, collection, change, error_code in [
        ("the same pair value + document twice", db.value_docs, {}, 11000),
        ("a pair with an _id that does not match", db.value_docs, {"_id": f"{ALICE}|{DOC_2}"}, 121),
        ("the same file_key twice", db.documents, {**new_doc, "file_key": "1.pdf"}, 11000),
        ("a date with the status missing", db.documents, {**new_doc, "date_status": "missing"}, 121),
        ("11 values in the preview", db.documents, {**new_doc, "top_values": [{}] * 11}, 121),
        ("an amount that is a float", db.transactions, {**new_txn, "amount": 1.5}, 121),
        ("a document ID with the status not_found", db.transactions, {**new_txn, "doc_status": "not_found"}, 121),
    ]:
        document = collection.find_one({"date_status": "usable"})        # a good document, we change one thing
        document.update(change)
        try:
            collection.insert_one(document)
            check(f"refused: {name}", "saved", error_code)
        except WriteError as error:
            check(f"refused: {name}", error.code, error_code)


def test_recovery(db, pg):
    """Chapter 9: a fix in PostgreSQL (the source of truth) and the import of the changed part, two times."""
    old_cursor = run_operation(db, "v1", doc_id=DOC_2)["next_cursor"]

    pg.execute("UPDATE z1.financial_transaction SET amount = amount + 12.34 WHERE id = 1")
    for attempt in ["first", "second"]:
        run_import(pg, db, ["transactions"])
        check(f"fix of an amount, {attempt} import: sum 0.00 + 12.34, still 4 transactions",
              f2_groups(db)[1], ["SetA", "2005-03", "USD", "food", 4, 3, 1, "12.34"])
    transactions = run_operation(db, "f1")["items"]
    check("fix of an amount: F1", [row["amount"] for row in transactions if row["txn_id"] == TXN_1], ["22.44"])

    pg.execute("""UPDATE z1.document SET dataset = 'SetB', date_raw = '2007-01-01', date_from = '2007-01-01',
                  date_to = '2007-01-01' WHERE id = 1""")
    for attempt in ["first", "second"]:
        run_import(pg, db, ["documents"])
        name = f"fix of a document, {attempt} import: "
        card = run_operation(db, "d2", doc_id=DOC_1)
        check(name + "D2", [card["dataset"], card["date"]], ["SetB", "2007-01-01"])
        card = run_operation(db, "v2", value_id=ALICE, dataset="SetB")["items"][0]
        check(name + "V2", [card["doc_id"], card["date"]], [DOC_1, "2007-01-01"])
        summary = run_operation(db, "v3", value_id=ALICE)
        check(name + "V3 counts", [summary["doc_count"], summary["mention_count"]], [4, 6])
        check(name + "V3 groups", summary["groups"], [{"dataset": "SetA", "year": 2026, "docs": 1},
                                                      {"dataset": "SetB", "year": 2007, "docs": 1},
                                                      {"dataset": "SetB", "year": None, "docs": 2}])
    check("a cursor from before the import is refused",
          run_operation(db, "v1", doc_id=DOC_2, cursor=old_cursor)["status"], "error")


def main():
    db, pg = create_test_databases()
    test_normalization()
    test_documents(db)
    test_values(db)
    test_events(db)
    test_transactions(db)
    test_rules(db)
    test_recovery(db, pg)

    pg.close()
    db.client.drop_database(TEST)
    in_postgres_container(f"dropdb -U postgres {TEST}")
    finish()


if __name__ == "__main__":
    main()
