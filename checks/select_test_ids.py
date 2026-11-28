"""Reproducible choice of the test cases from the Z1 data and its cardinalities (section 7).

Run before any performance measurement:
    venv\\Scripts\\python.exe checks\\select_test_ids.py      -> checks/test_ids.json

Every ID is chosen by an SQL query with a deterministic order (metric, then id), never typed by hand.
The file stores the cases with their parameters, what each one covers and the query numbers it came from.
"""
import json
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from checks.sql_ops import CARD, DOC_DAY, DOC_TYPE_JOIN, rows  # noqa: E402
from z3.config import SOURCE_REVISION, pg_connect  # noqa: E402

OUT = Path(__file__).resolve().parent / "test_ids.json"
SEED = 20261128                      # stored for the benchmark (order of systems / cases)


def doc(n):
    return f"doc:{n:020d}"


def event(n):
    return f"event:{n:020d}"


def one(pg, sql, p=None):
    r = rows(pg, sql, p)
    return r[0] if r else None


def main():
    cases = []
    absent = []                      # wanted situations that the source does not contain

    def case(name, op, args, covers, start_after=None, max_pages=None, expect="ok", compare="pages"):
        """compare='pages': every page against the SQL page after the same boundary;
        'concat': all MongoDB pages joined against one complete SQL list (for very long lists)."""
        cases.append({"name": name, "op": op, "args": args, "start_after": start_after, "max_pages": max_pages,
                      "expect": expect, "compare": compare, "covers": covers})

    with pg_connect() as pg:
        pg.execute("SET max_parallel_workers_per_gather = 0")

        # ------------------------------------------------------------ documents
        many_values = one(pg, """SELECT document_id AS id, count(DISTINCT value_id) AS n FROM z3ref.mention_value
                                 GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 1""")
        eleven = one(pg, """SELECT document_id AS id FROM z3ref.mention_value GROUP BY 1
                            HAVING count(DISTINCT value_id) = 11 ORDER BY 1 LIMIT 1""")
        ten = one(pg, """SELECT document_id AS id FROM z3ref.mention_value GROUP BY 1
                         HAVING count(DISTINCT value_id) = 10 ORDER BY 1 LIMIT 1""")
        tied = one(pg, """SELECT document_id AS id FROM (SELECT document_id, value_id, count(*) AS m
                                                         FROM z3ref.mention_value GROUP BY 1, 2) g
                          GROUP BY 1 HAVING count(DISTINCT value_id) BETWEEN 21 AND 60 AND count(DISTINCT m) = 1
                          ORDER BY 1 LIMIT 1""")
        no_values = one(pg, """SELECT d.id FROM z1.document d WHERE NOT EXISTS
                               (SELECT 1 FROM z3ref.mention_value mv WHERE mv.document_id = d.id) ORDER BY d.id LIMIT 1""")
        many_events = one(pg, """SELECT document_id AS id, count(DISTINCT event_id) AS n FROM z1.event_source
                                 WHERE document_id IS NOT NULL GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 1""")
        many_chunks = one(pg, """SELECT document_id AS id, count(*) AS n FROM z1.chunk GROUP BY 1
                                 ORDER BY 2 DESC, 1 LIMIT 1""")
        eleven_chunks = one(pg, "SELECT document_id AS id FROM z1.chunk GROUP BY 1 HAVING count(*) = 11 ORDER BY 1 LIMIT 1")
        no_chunks = one(pg, """SELECT d.id FROM z1.document d WHERE NOT EXISTS
                               (SELECT 1 FROM z1.chunk c WHERE c.document_id = d.id) ORDER BY d.id LIMIT 1""")
        largest_text = one(pg, "SELECT id, length(full_text) AS n FROM z1.document ORDER BY octet_length(full_text) DESC, id LIMIT 1")
        empty_text = one(pg, "SELECT id FROM z1.document WHERE full_text = '' ORDER BY id LIMIT 1")
        short_text = one(pg, "SELECT id FROM z1.document WHERE length(full_text) = 500 ORDER BY id LIMIT 1")
        by_status = {s: one(pg, f"""SELECT * FROM (SELECT d.id, {CARD} FROM z1.document d {DOC_TYPE_JOIN}) s
                                    WHERE s.date_status = %(s)s ORDER BY s.id LIMIT 1""", {"s": s})
                     for s in ("usable", "missing", "imprecise", "unparseable", "out_of_window")}
        max_doc = one(pg, "SELECT max(id) AS id FROM z1.document")["id"]

        for name, r, covers in (("many values (D2 preview + 4 200 in V1)", many_values, "document with many values"),
                                ("11 values: preview has_more", eleven, "D2 preview has_more with one more value"),
                                ("10 values: preview complete", ten, "D2 preview without continuation"),
                                ("no values", no_values, "empty value list"),
                                ("many related events", many_events, "D2 events: several pages, each event once"),
                                ("largest text", largest_text, "full text in several parts, 13 MB"),
                                ("empty text", empty_text, "empty text gives an empty preview"),
                                ("text of exactly 500 code points", short_text, "has_more_text boundary")):
            case(f"D2 {name}", "d2", {"doc_id": doc(r["id"])}, covers)
        for status, r in by_status.items():
            if r is None:
                absent.append(f"D2 date {status}")
            else:
                case(f"D2 date {status}", "d2", {"doc_id": doc(r["id"])}, f"date status {status} (missing date)")
        case("D2 unknown document", "d2", {"doc_id": doc(max_doc + 1)}, "non-existent ID", expect="not_found")
        case("text of the largest document", "text", {"doc_id": doc(largest_text["id"])}, "full text from D2")
        case("text of an empty document", "text", {"doc_id": doc(empty_text["id"])}, "empty text")

        case("D3 many chunks", "d3", {"doc_id": doc(many_chunks["id"])}, "document with many chunks, every page")
        case("D3 11 chunks", "d3", {"doc_id": doc(eleven_chunks["id"])}, "last incomplete page (1 chunk)")
        case("D3 no chunks", "d3", {"doc_id": doc(no_chunks["id"])}, "existing parent without items: empty list")
        case("D3 unknown document", "d3", {"doc_id": doc(max_doc + 1)}, "non-existent ID", expect="not_found")

        case("V1 continuation of the D2 preview", "v1", {"doc_id": doc(many_values["id"])},
             "D2 preview + V1 continuation, nothing skipped or repeated", start_after="after_d2_preview")
        case("V1 all values of the document", "v1", {"doc_id": doc(many_values["id"])}, "many values, every page")
        case("V1 type filter", "v1", {"doc_id": doc(many_values["id"]), "value_type": " Person"},
             "type filter (trim + lower case), new first page")
        case("V1 equal mention counts", "v1", {"doc_id": doc(tied["id"])}, "ties broken by value id, several pages")
        case("V1 no values", "v1", {"doc_id": doc(no_values["id"])}, "empty list")

        # ------------------------------------------------------------ D1
        group = one(pg, f"""SELECT s.dataset, s.doc_type, count(*) AS n FROM
                              (SELECT {CARD} FROM z1.document d {DOC_TYPE_JOIN}) s
                            WHERE s.doc_type IS NOT NULL GROUP BY 1, 2
                            HAVING count(*) BETWEEN 1000 AND 5000 AND count(*) FILTER (WHERE s.day IS NULL) >= 100
                            ORDER BY 3, 1, 2 LIMIT 1""")
        same_day = one(pg, f"""SELECT d.dataset, {DOC_DAY} AS day, count(*) AS n FROM z1.document d
                               WHERE {DOC_DAY} IS NOT NULL GROUP BY 1, 2 HAVING count(*) BETWEEN 41 AND 59
                               ORDER BY 3 DESC, 1, 2 LIMIT 1""")
        d1_deep = one(pg, f"""SELECT s.day, s.doc_id FROM (SELECT d.id, {CARD} FROM z1.document d {DOC_TYPE_JOIN}) s
                              ORDER BY s.day DESC NULLS LAST, s.id OFFSET 99999 LIMIT 1""")
        d1_undated = one(pg, f"SELECT min(d.id) AS id FROM z1.document d WHERE {DOC_DAY} IS NULL")
        case("D1 dataset + document type", "d1",
             {"dataset": group["dataset"], "doc_type": "  " + group["doc_type"].upper() + " "},
             "filters with input normalization, undated last, every page")
        case("D1 + undated_only", "d1", {"dataset": group["dataset"], "doc_type": group["doc_type"], "undated_only": True},
             "undated_only")
        case("D1 one day with many documents", "d1",
             {"dataset": same_day["dataset"], "date_from": same_day["day"].isoformat(),
              "date_to": (same_day["day"] + timedelta(days=1)).isoformat()},
             "many records with the same date, last incomplete page, period [from, to)")
        case("D1 no filter, first pages", "d1", {}, "whole archive", max_pages=3)
        case("D1 no filter, after 100 000 documents", "d1", {}, "deep page", max_pages=3,
             start_after=[d1_deep["day"].isoformat() if d1_deep["day"] else None, d1_deep["doc_id"]])
        case("D1 no filter, undated part", "d1", {}, "pages after the last dated document", max_pages=3,
             start_after=[None, doc(d1_undated["id"] - 1)])
        case("D1 unknown dataset", "d1", {"dataset": "no such dataset"}, "empty result")
        case("D1 period before all documents", "d1", {"date_from": "1900-01-01", "date_to": "1900-01-02"},
             "empty result at the window start")

        # ------------------------------------------------------------ V2 / V3
        biggest = one(pg, """SELECT value_id, count(DISTINCT document_id) AS n FROM z3ref.mention_value
                             GROUP BY 1 ORDER BY 2 DESC, value_id COLLATE "C" LIMIT 1""")
        single = one(pg, """SELECT value_id FROM z3ref.mention_value GROUP BY 1 HAVING count(DISTINCT document_id) = 1
                            ORDER BY value_id COLLATE "C" LIMIT 1""")
        multi = one(pg, """SELECT value_id, count(DISTINCT document_id) AS n FROM z3ref.mention_value GROUP BY 1
                           HAVING count(DISTINCT document_id) BETWEEN 41 AND 59 ORDER BY value_id COLLATE "C" LIMIT 1""")
        most_groups = one(pg, f"""SELECT mv.value_id, count(DISTINCT (d.dataset, extract(year FROM {DOC_DAY}))) AS n
                                  FROM z3ref.mention_value mv JOIN z1.document d ON d.id = mv.document_id
                                  WHERE mv.value_id IN (SELECT value_id FROM z3ref.mention_value GROUP BY 1
                                                        HAVING count(DISTINCT document_id) > 1000)
                                  GROUP BY 1 ORDER BY 2 DESC, value_id COLLATE "C" LIMIT 1""")
        big_ds = one(pg, f"""SELECT d.dataset, extract(year FROM {DOC_DAY})::int AS year, count(*) AS n
                             FROM z3ref.mention_value mv JOIN z1.document d ON d.id = mv.document_id
                             WHERE mv.value_id = %(v)s AND {DOC_DAY} IS NOT NULL GROUP BY 1, 2
                             ORDER BY 3 DESC, 1, 2 LIMIT 1""", {"v": biggest["value_id"]})
        positions = {}
        for k in (10_000, 200_000):
            r = one(pg, f"""SELECT s.day, s.doc_id FROM
                              (SELECT DISTINCT d.id, {CARD} FROM z3ref.mention_value mv
                               JOIN z1.document d ON d.id = mv.document_id {DOC_TYPE_JOIN}
                               WHERE mv.value_id = %(v)s) s
                            ORDER BY s.day DESC NULLS LAST, s.id OFFSET %(k)s LIMIT 1""",
                    {"v": biggest["value_id"], "k": k - 1})
            positions[k] = [r["day"].isoformat() if r["day"] else None, r["doc_id"]]
        v = biggest["value_id"]
        case("V2 largest history, first pages", "v2", {"value_id": v}, f"largest history ({biggest['n']} documents)",
             max_pages=3)
        case("V2 largest history after 10 000 documents", "v2", {"value_id": v}, "deep page (>= 10 000)",
             start_after=positions[10_000], max_pages=3)
        case("V2 largest history after 200 000 documents", "v2", {"value_id": v}, "very deep page",
             start_after=positions[200_000], max_pages=3)
        case("V2 largest history, all pages", "v2", {"value_id": v},
             "one multi-page history walked completely", compare="concat")
        case("V2 largest history, dataset + year", "v2",
             {"value_id": v, "dataset": big_ds["dataset"], "date_from": f"{big_ds['year']}-01-01",
              "date_to": f"{big_ds['year'] + 1}-01-01"}, "dataset + period filter")
        case("V2 largest history, undated_only", "v2", {"value_id": v, "undated_only": True}, "undated documents only",
             max_pages=5)
        case("V2 small history (1 document)", "v2", {"value_id": single["value_id"]}, "small history")
        case("V2 history of 41-59 documents", "v2", {"value_id": multi["value_id"]}, "3 pages, last incomplete")
        case("V2 unknown value", "v2", {"value_id": "val:0000000000000000"}, "non-existent ID", expect="not_found")
        for name, r in (("largest history", biggest), ("small history", single), ("most groups", most_groups)):
            case(f"V3 {name}", "v3", {"value_id": r["value_id"]}, "exact counts and all (dataset, year) groups")
        case("V3 unknown value", "v3", {"value_id": "val:0000000000000000"}, "non-existent ID", expect="not_found")

        # ------------------------------------------------------------ K1 / K2
        month = one(pg, """SELECT date_trunc('month', event_date)::date AS m, count(*) AS n FROM z1.event
                           WHERE event_date IS NOT NULL GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 1""")
        multi_day = one(pg, """SELECT id, event_date AS s, event_end_date AS e FROM z1.event
                               WHERE event_end_date > event_date ORDER BY event_end_date - event_date DESC, id LIMIT 1""")
        one_day = one(pg, "SELECT id, event_date AS s FROM z1.event WHERE event_end_date IS NULL "
                          "AND event_date IS NOT NULL ORDER BY id LIMIT 1")
        top_type = one(pg, """SELECT event_type FROM z1.event WHERE event_date >= %(m)s AND event_date < %(m)s + 31
                              GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT 1""", {"m": month["m"]})
        m = month["m"]
        case("K1 busiest 31 days", "k1", {"mode": "range", "date_from": m.isoformat(),
                                          "date_to": (m + timedelta(days=31)).isoformat()}, "range, several pages")
        case("K1 busiest 31 days + type", "k1", {"mode": "range", "event_type": top_type["event_type"],
                                                 "date_from": m.isoformat(), "date_to": (m + timedelta(days=31)).isoformat()},
             "exact type filter")
        s, e = multi_day["s"], multi_day["e"]
        for name, f, t in (("multi-day event, period ends at its start (excluded)", s - timedelta(days=7), s),
                           ("multi-day event, period contains its first day", s - timedelta(days=7), s + timedelta(days=1)),
                           ("multi-day event, period is its last day", e, e + timedelta(days=1)),
                           ("multi-day event, period starts after its end (excluded)", e + timedelta(days=1),
                            e + timedelta(days=8)),
                           ("one-day event, its day", one_day["s"], one_day["s"] + timedelta(days=1))):
            case(f"K1 {name}", "k1", {"mode": "range", "date_from": f.isoformat(), "date_to": t.isoformat()},
                 f"period boundaries [from, to) around {event(multi_day['id'] if 'multi' in name else one_day['id'])}")
        case("K1 undated", "k1", {"mode": "undated"}, "events without a usable start")
        case("K1 invalid_interval", "k1", {"mode": "invalid_interval"},
             "none in the source: also covered by checks/synthetic_tests.py")
        case("K1 empty period", "k1", {"mode": "range", "date_from": "1900-01-01", "date_to": "1900-01-31"}, "empty result")

        most_p = one(pg, "SELECT event_id AS id FROM z1.event_participant GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT 1")
        most_s = one(pg, "SELECT event_id AS id FROM z1.event_source GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT 1")
        mixed = one(pg, """SELECT event_id AS id FROM z1.event_source GROUP BY 1
                           HAVING bool_or(document_id IS NULL) AND bool_or(document_id IS NOT NULL) ORDER BY 1 LIMIT 1""")
        unresolved = one(pg, """SELECT event_id AS id FROM z1.event_source GROUP BY 1
                                HAVING bool_and(document_id IS NULL) ORDER BY 1 LIMIT 1""")
        no_part = one(pg, """SELECT e.id FROM z1.event e WHERE NOT EXISTS
                             (SELECT 1 FROM z1.event_participant p WHERE p.event_id = e.id) ORDER BY e.id LIMIT 1""")
        max_event = one(pg, "SELECT max(id) AS id FROM z1.event")["id"]
        for name, r in (("most participants", most_p), ("most sources", most_s),
                        ("resolved and unresolved sources", mixed), ("only unresolved sources", unresolved),
                        ("no participants", no_part)):
            if r is None:
                absent.append(f"K2 {name}")
            else:
                case(f"K2 {name}", "k2", {"event_id": event(r["id"])}, "each list paged on its own")
        case("K2 unknown event", "k2", {"event_id": event(max_event + 1)}, "non-existent ID", expect="not_found")

        # ------------------------------------------------------------ F1 / F2
        many_txn = one(pg, """SELECT document_id AS id FROM z1.financial_transaction WHERE document_id IS NOT NULL
                              GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT 1""")
        cur_cat = one(pg, """SELECT currency, merchant_category FROM z1.financial_transaction
                             WHERE merchant_category IS NOT NULL GROUP BY 1, 2
                             HAVING count(*) BETWEEN 100 AND 2000 ORDER BY count(*) DESC, 1, 2 LIMIT 1""")
        busy_year = one(pg, """SELECT extract(year FROM transaction_date)::int AS y FROM z1.financial_transaction
                               WHERE transaction_date IS NOT NULL GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT 1""")["y"]
        amounts = one(pg, """SELECT count(*) FILTER (WHERE amount = 0) AS zero, count(*) FILTER (WHERE amount < 0) AS negative,
                                    count(*) FILTER (WHERE amount IS NULL) AS missing FROM z1.financial_transaction""")
        case("F1 all transactions", "f1", {}, f"every page; amounts zero {amounts['zero']}, negative "
             f"{amounts['negative']}, missing {amounts['missing']}")
        case("F1 one document", "f1", {"doc_id": doc(many_txn["id"])}, "D2 -> F1 with the document filter")
        case("F1 currency + category", "f1", {"currency": cur_cat["currency"], "category": cur_cat["merchant_category"]},
             "exact filters")
        case("F1 currency not in the source", "f1", {"currency": "EUR"}, "empty result (all source amounts are USD)")
        case("F1 one year", "f1", {"date_from": f"{busy_year}-01-01", "date_to": f"{busy_year + 1}-01-01"}, "period")
        case("F1 undated_only", "f1", {"undated_only": True}, "transactions without a usable date")
        case("F1 document without transactions", "f1", {"doc_id": doc(no_values["id"])}, "empty list")
        case("F1 unknown document", "f1", {"doc_id": doc(max_doc + 1)}, "non-existent parent", expect="not_found")
        case("F2 all", "f2", {}, "exact sums of known amounts, null sum, missing groups last")
        case("F2 one currency", "f2", {"currency": "USD"}, "currency filter")
        case("F2 one year", "f2", {"date_from": f"{busy_year}-01-01", "date_to": f"{busy_year + 1}-01-01"}, "period")
        case("F2 undated_only", "f2", {"undated_only": True}, "unknown month group (null)")
        case("F2 currency + category", "f2", {"currency": cur_cat["currency"], "category": cur_cat["merchant_category"]},
             "exact filters")

    # ------------------------------------------------------------ invalid input (MongoDB must answer error)
    for name, op, args in (
            ("bad document id", "d2", {"doc_id": "doc:12"}),
            ("event id given as document", "d2", {"doc_id": "event:00000000000000000001"}),
            ("bad value id", "v3", {"value_id": "val:xyz"}),
            ("period from = to", "d1", {"date_from": "2005-01-01", "date_to": "2005-01-01"}),
            ("period not an exact day", "d1", {"date_from": "2005-01", "date_to": "2006-01-01"}),
            ("only one bound", "f1", {"date_from": "2005-01-01"}),
            ("period + undated_only", "v2", {"value_id": "val:0000000000000000", "date_from": "2005-01-01",
                                             "date_to": "2006-01-01", "undated_only": True}),
            ("K1 range of 32 days", "k1", {"mode": "range", "date_from": "2013-03-01", "date_to": "2013-04-02"}),
            ("K1 unknown mode", "k1", {"mode": "weekly"}),
            ("K1 undated with a period", "k1", {"mode": "undated", "date_from": "2013-03-01", "date_to": "2013-03-02"}),
            ("unsupported value type", "v1", {"doc_id": doc(1), "value_type": "money"}),
            ("cursor that is not a cursor", "d1", {"cursor": "abc"})):
        case(f"error: {name}", op, args, "invalid input returns an error", expect="error")

    OUT.write_text(json.dumps({"source_revision": SOURCE_REVISION, "seed": SEED, "absent_in_source": absent, "cases": cases},
                              indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    print(f"{len(cases)} test cases written to {OUT}; not in the source: {absent}")


if __name__ == "__main__":
    main()
