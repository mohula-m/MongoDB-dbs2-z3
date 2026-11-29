"""Reproducible choice of the benchmark cases from the Z1 cardinalities, before any measurement.

Run:  venv\\Scripts\\python.exe bench\\select_cases.py      -> bench/cases.json

Common case = the median cardinality, large case = the maximum; ties are broken by the smallest id.
The deep-page boundaries are logical positions [date, doc_id] taken from SQL over Z1.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from checks.sql_ops import CARD, DOC_TYPE_JOIN, rows  # noqa: E402
from z3.config import SOURCE_REVISION, pg_connect  # noqa: E402

HERE = Path(__file__).resolve().parent
SEED = 20261129                     # order of the two systems in every run


def doc(n):
    return f"doc:{n:020d}"


def one(pg, sql, p=None):
    return rows(pg, sql, p)[0]


def main():
    with pg_connect() as pg:
        # documents: number of distinct values per document (only documents that have values)
        per_doc = """SELECT document_id AS id, count(DISTINCT value_id) AS n FROM z3ref.mention_value GROUP BY 1"""
        median_values = one(pg, f"SELECT percentile_disc(0.5) WITHIN GROUP (ORDER BY n) AS m FROM ({per_doc}) g")["m"]
        typical_doc = one(pg, f"SELECT id, n FROM ({per_doc}) g WHERE n = %(m)s ORDER BY id LIMIT 1", {"m": median_values})
        most_values = one(pg, f"SELECT id, n FROM ({per_doc}) g ORDER BY n DESC, id LIMIT 1")
        most_events = one(pg, """SELECT document_id AS id, count(DISTINCT event_id) AS n FROM z1.event_source
                                 WHERE document_id IS NOT NULL GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 1""")

        # values: number of documents per value; "typical" among values with more than one page (> 20)
        per_value = "SELECT value_id, count(DISTINCT document_id) AS n FROM z3ref.mention_value GROUP BY 1"
        median_docs = one(pg, f"""SELECT percentile_disc(0.5) WITHIN GROUP (ORDER BY n) AS m
                                  FROM ({per_value}) g WHERE n > 20""")["m"]
        typical_value = one(pg, f"""SELECT value_id, n FROM ({per_value}) g WHERE n = %(m)s
                                    ORDER BY value_id COLLATE "C" LIMIT 1""", {"m": median_docs})
        biggest = one(pg, f"SELECT value_id, n FROM ({per_value}) g ORDER BY n DESC, value_id COLLATE \"C\" LIMIT 1")
        v = biggest["value_id"]
        positions = {}
        for k in (10_000, 200_000):
            r = one(pg, f"""SELECT s.day, s.doc_id FROM
                              (SELECT DISTINCT d.id, {CARD} FROM z3ref.mention_value mv
                               JOIN z1.document d ON d.id = mv.document_id {DOC_TYPE_JOIN}
                               WHERE mv.value_id = %(v)s) s
                            ORDER BY s.day DESC NULLS LAST, s.id OFFSET %(k)s LIMIT 1""", {"v": v, "k": k - 1})
            positions[k] = [r["day"].isoformat() if r["day"] else None, r["doc_id"]]

    def case(name, kind, op, args, cardinality, after=None, depth=None):
        return {"name": name, "kind": kind, "op": op, "args": args, "cardinality": cardinality,
                "after": after, "depth": depth}

    cases = [
        case("D2 typical document", "common", "d2", {"doc_id": doc(typical_doc["id"])},
             f"{typical_doc['n']} values (median of documents with values)"),
        case("D2 most values", "large", "d2", {"doc_id": doc(most_values["id"])}, f"{most_values['n']} values"),
        case("D2 most events", "large", "d2", {"doc_id": doc(most_events["id"])}, f"{most_events['n']} events"),
        case("V2 typical history, first page", "common", "v2", {"value_id": typical_value["value_id"]},
             f"{typical_value['n']} documents (median of values with > 20)"),
        case("V2 most frequent value, first page", "large", "v2", {"value_id": v}, f"{biggest['n']} documents"),
        case("V2 most frequent value, after 10 000", "large", "v2", {"value_id": v}, f"{biggest['n']} documents",
             after=positions[10_000], depth=10_000),
        case("V2 most frequent value, after 200 000", "large", "v2", {"value_id": v}, f"{biggest['n']} documents",
             after=positions[200_000], depth=200_000),
    ]
    out = {"source_revision": SOURCE_REVISION, "seed": SEED, "runs": 10, "timeout_s": 30, "cases": cases}
    (HERE / "cases.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for c in cases:
        print(f"{c['name']:42} {c['cardinality']}")


if __name__ == "__main__":
    main()
