"""Step 5: compares all ten operations with independent SQL queries over the tables of Z1.

SQL returns the whole list at once. From MongoDB we read page after page, as the user would do.
Both lists must be the same: the same items in the same order, nothing is missing or twice.

Run:  python step5_compare_with_sql.py          all operations
      python step5_compare_with_sql.py v2 v3    only some of them
      names: d1 d2 d3 v1 v2 v3 k1 k2, f (F1 and F2 together), input (wrong inputs)
"""
import json
import sys
from datetime import timedelta
from pathlib import Path

from app.check import check, finish
from app.common import connect_mongo, connect_postgres, day_to_text, text_to_day
from run import run_operation

SQL_PARAMETERS = ["dataset", "doc_type", "date_from", "date_to", "doc_id", "value_id", "value_type", "event_id",
                  "event_type", "mode", "currency", "category", "last_date", "last_id", "skip", "limit"]


def run_sql(pg, name, **arguments):
    """Runs the query from the file sql/<name>.sql. A parameter that is not given is NULL."""
    parameters = dict.fromkeys(SQL_PARAMETERS)
    parameters["undated_only"] = False
    parameters.update(arguments)
    return pg.execute(Path(f"sql/{name}.sql").read_text(encoding="utf-8"), parameters).fetchall()


def read_all_pages(db, operation, arguments, part=None, cursor_name="cursor", cursor=None, max_pages=None):
    """Reads page after page, always with the cursor from the previous page. Returns all items together.
    D2 and K2 return two lists with their own cursors, there `part` is the name of the list."""
    items = []
    pages = 0
    while True:
        if cursor:
            arguments = {**arguments, cursor_name: cursor}
        answer = run_operation(db, operation, **arguments)
        page = answer[part] if part else answer
        items += page["items"]
        pages += 1
        cursor = page["next_cursor"]
        if not page["has_more"] or pages == max_pages:
            return items


def next_day(text, days=1):
    return day_to_text(text_to_day(text) + timedelta(days=days))


# ------------------------------------------------------------ one function for every operation

def check_d1(db, pg, ids):
    dataset_and_type = {"dataset": ids["d1_dataset"], "doc_type": ids["d1_doc_type"]}
    for name, arguments in [
        ("dataset and type", dataset_and_type),
        ("only undated documents", {**dataset_and_type, "undated_only": True}),
        ("one day, all dates are equal", {"date_from": ids["d1_day"], "date_to": next_day(ids["d1_day"])}),
        ("empty result", {"dataset": "no such dataset"}),
    ]:
        check(f"D1 {name}", read_all_pages(db, "d1", arguments), run_sql(pg, "d1", **arguments))
    check("D1 without filters, first 50 pages", read_all_pages(db, "d1", {}, max_pages=50), run_sql(pg, "d1", limit=1000))


def check_d2(db, pg, ids):
    for name, doc_id in ids.items():
        if not name.startswith("doc_") or doc_id is None:
            continue
        answer = run_operation(db, "d2", doc_id=doc_id)
        card = run_sql(pg, "d2_card", doc_id=doc_id)[0]
        check(f"D2 {name}: card and preview", {field: answer[field] for field in card}, card)
        values = run_sql(pg, "v1", doc_id=doc_id)
        check(f"D2 {name}: first 10 values", answer["values"]["items"], values[:10])
        check(f"D2 {name}: are there more values", answer["values"]["has_more"], len(values) > 10)
        events = read_all_pages(db, "d2", {"doc_id": doc_id}, "events", "events_cursor")
        check(f"D2 {name}: events", events, run_sql(pg, "d2_events", doc_id=doc_id))
    check("D2 unknown document", run_operation(db, "d2", doc_id=ids["unknown_doc"]), {"status": "not_found"})

    for name in ["doc_longest_text", "doc_empty_text"]:
        row = pg.execute("SELECT full_text FROM z1.document WHERE id = z3.id_number(%s)", [ids[name]]).fetchone()
        check(f"full text of {name}", run_operation(db, "text", doc_id=ids[name])["text"], row["full_text"])


def check_d3(db, pg, ids):
    for name in ["doc_most_chunks", "doc_11_chunks", "doc_no_chunks"]:
        arguments = {"doc_id": ids[name]}
        check(f"D3 {name}", read_all_pages(db, "d3", arguments), run_sql(pg, "d3", **arguments))
    check("D3 unknown document", run_operation(db, "d3", doc_id=ids["unknown_doc"]), {"status": "not_found"})


def check_v1(db, pg, ids):
    for name in ["doc_most_values", "doc_11_values", "doc_10_values", "doc_equal_mentions", "doc_no_values"]:
        arguments = {"doc_id": ids[name]}
        expected = run_sql(pg, "v1", **arguments)
        check(f"V1 {name}", read_all_pages(db, "v1", arguments), expected)
        # 10 values from D2, then V1 with the cursor from D2
        detail = run_operation(db, "d2", **arguments)["values"]
        values = detail["items"]
        if detail["has_more"]:
            values += read_all_pages(db, "v1", arguments, cursor=detail["next_cursor"])
        check(f"V1 {name}: continues after D2", values, expected)
    arguments = {"doc_id": ids["doc_most_values"], "value_type": "person"}
    check("V1 only persons", read_all_pages(db, "v1", arguments), run_sql(pg, "v1", **arguments))
    check("V1 unknown document", run_operation(db, "v1", doc_id=ids["unknown_doc"]), {"status": "not_found"})


def check_v2(db, pg, ids):
    most = ids["value_most_docs"]
    # one group from V3 (dataset + year) that has some pages of documents
    groups = run_sql(pg, "v3_groups", value_id=most)
    group = [group for group in groups if group["year"] and 100 < group["docs"] < 1000][0]
    one_group = {"dataset": group["dataset"], "date_from": f"{group['year']}-01-01",
                 "date_to": f"{group['year'] + 1}-01-01"}
    for name, arguments in [
        ("value with 1 document", {"value_id": ids["value_1_doc"]}),
        ("value with 50 documents, the last page is not full", {"value_id": ids["value_50_docs"]}),
        ("the most frequent value, all pages", {"value_id": most}),
        ("the most frequent value, undated documents", {"value_id": most, "undated_only": True}),
        (f"the most frequent value, one dataset and year with {group['docs']} documents",
         {"value_id": most, **one_group}),
        ("empty result", {"value_id": most, "dataset": "no such dataset"}),
    ]:
        check(f"V2 {name}", read_all_pages(db, "v2", arguments), run_sql(pg, "v2", **arguments))
    answer = run_operation(db, "v2", value_id=most)
    value = run_sql(pg, "v2_value", value_id=most)[0]
    check("V2 type and text of the value", {field: answer[field] for field in value}, value)
    check("V2 unknown value", run_operation(db, "v2", value_id="val:0000000000000000"), {"status": "not_found"})


def check_v3(db, pg, ids):
    for name in ["value_most_docs", "value_common", "value_1_doc"]:
        expected = run_sql(pg, "v3", value_id=ids[name])[0]
        expected["groups"] = run_sql(pg, "v3_groups", value_id=ids[name])
        check(f"V3 {name}: {len(expected['groups'])} groups", run_operation(db, "v3", value_id=ids[name]), expected)
    check("V3 unknown value", run_operation(db, "v3", value_id="val:0000000000000000"), {"status": "not_found"})


def check_k1(db, pg, ids):
    month, day = ids["busy_month"], ids["one_day_event"]
    start, end = ids["long_event_start"], ids["long_event_end"]
    for name, date_from, date_to in [
        ("31 days with most events", month, next_day(month, 31)),
        ("one-day event: its day", day, next_day(day)),
        ("one-day event: the next day", next_day(day), next_day(day, 2)),
        ("long event: the day before", next_day(start, -1), start),
        ("long event: its first day", start, next_day(start)),
        ("long event: its last day", end, next_day(end)),
        ("long event: the day after", next_day(end), next_day(end, 2)),
        ("empty result", "1900-01-01", "1900-02-01"),
    ]:
        arguments = {"mode": "range", "date_from": date_from, "date_to": date_to}
        check(f"K1 {name}", read_all_pages(db, "k1", arguments), run_sql(pg, "k1_range", **arguments))
    arguments = {"mode": "range", "date_from": month, "date_to": next_day(month, 31), "event_type": ids["event_type"]}
    check("K1 one type of events", read_all_pages(db, "k1", arguments), run_sql(pg, "k1_range", **arguments))
    for mode in ["undated", "invalid_interval"]:
        check(f"K1 {mode}", read_all_pages(db, "k1", {"mode": mode}), run_sql(pg, "k1_other", mode=mode))


def check_k2(db, pg, ids):
    for name in ["event_most_participants", "event_most_sources", "event_unresolved_source"]:
        arguments = {"event_id": ids[name]}
        answer = run_operation(db, "k2", **arguments)
        event = run_sql(pg, "k2_event", **arguments)[0]
        check(f"K2 {name}", {field: answer[field] for field in event}, event)
        check(f"K2 {name}: participants", read_all_pages(db, "k2", arguments, "participants", "participants_cursor"),
              run_sql(pg, "k2_participants", **arguments))
        check(f"K2 {name}: sources", read_all_pages(db, "k2", arguments, "sources", "sources_cursor"),
              run_sql(pg, "k2_sources", **arguments))
    check("K2 unknown event", run_operation(db, "k2", event_id=ids["unknown_event"]), {"status": "not_found"})


def check_f(db, pg, ids):
    """F1 and F2 use the same filters over the same transactions."""
    for name, arguments in [
        ("without filters", {}),
        ("undated", {"undated_only": True}),
        ("one year", {"date_from": "2018-01-01", "date_to": "2019-01-01"}),
        ("dataset, currency and category",
         {"dataset": ids["txn_dataset"], "currency": "USD", "category": ids["txn_category"]}),
        ("empty result", {"currency": "no such currency"}),
    ]:
        check(f"F1 {name}", read_all_pages(db, "f1", arguments), run_sql(pg, "f1", **arguments))
        check(f"F2 {name}", run_operation(db, "f2", **arguments)["groups"], run_sql(pg, "f2", **arguments))
    arguments = {"doc_id": ids["doc_most_transactions"]}
    check("F1 transactions of one document", read_all_pages(db, "f1", arguments), run_sql(pg, "f1", **arguments))
    check("F1 unknown document", run_operation(db, "f1", doc_id=ids["unknown_doc"]), {"status": "not_found"})


def check_wrong_input(db, pg, ids):
    f1_cursor = run_operation(db, "f1")["next_cursor"]
    for name, operation, arguments in [
        ("ID that is not complete", "d2", {"doc_id": "doc:12"}),
        ("ID of an event instead of a document", "d2", {"doc_id": ids["unknown_event"]}),
        ("unknown type of values", "v1", {"doc_id": ids["doc_most_values"], "value_type": "date"}),
        ("empty period", "d1", {"date_from": "2005-01-01", "date_to": "2005-01-01"}),
        ("period without the end", "f1", {"date_from": "2005-01-01"}),
        ("a month instead of a day", "d1", {"date_from": "2005-01", "date_to": "2006-01-01"}),
        ("period and undated_only", "f2", {"date_from": "2005-01-01", "date_to": "2006-01-01", "undated_only": True}),
        ("32 days in K1", "k1", {"mode": "range", "date_from": "2005-01-01", "date_to": "2005-02-02"}),
        ("unknown mode in K1", "k1", {"mode": "week"}),
        ("text that is not a cursor", "d1", {"cursor": "abc"}),
        ("cursor of another operation", "d1", {"cursor": f1_cursor}),
        ("cursor with other filters", "f1", {"cursor": f1_cursor, "currency": "USD"}),
    ]:
        check(f"wrong input: {name}", run_operation(db, operation, **arguments).get("status"), "error")


CHECKS = {"d1": check_d1, "d2": check_d2, "d3": check_d3, "v1": check_v1, "v2": check_v2, "v3": check_v3,
          "k1": check_k1, "k2": check_k2, "f": check_f, "input": check_wrong_input}


def main():
    ids = json.loads(Path("results/test_ids.json").read_text(encoding="utf-8"))
    db = connect_mongo()
    pg = connect_postgres()
    for name in sys.argv[1:] or CHECKS:
        CHECKS[name](db, pg, ids)
    finish()


if __name__ == "__main__":
    main()
