"""Runs every test case of checks/test_ids.json in MongoDB (z3.ops) and in SQL over Z1 (checks/sql_ops.py)
and compares the whole answers: items with all fields, IDs, order, has_more, counts and sums.

Cursors have a different physical form in the two systems, so after every page the logical boundary
held by the MongoDB cursor must equal the SQL boundary, and both continue from it. A deep page starts
in both systems from the same boundary chosen by SQL (checks/select_test_ids.py).
Expected results come only from SQL over Z1, never from an export of the MongoDB model.

Run:  venv\\Scripts\\python.exe checks\\compare.py [name filter]   -> checks/compare_result.txt
Only IDs and field names are printed, never document texts.
"""
import hashlib
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from checks import sql_ops  # noqa: E402
from z3 import cursor as cursors, ops  # noqa: E402
from z3.config import mongo_db, pg_connect  # noqa: E402

HERE = Path(__file__).resolve().parent
LIST_OPS = {"d1", "d3", "v1", "v2", "k1", "f1"}


def strip(answer):
    """Drop what may differ physically: MongoDB cursors, SQL positions, the D2 command hints."""
    if isinstance(answer, dict):
        return {k: strip(v) for k, v in answer.items() if k not in ("next_cursor", "position", "links")}
    if isinstance(answer, list):
        return [strip(v) for v in answer]
    return answer


def first_difference(a, b, path=""):
    """Where two answers differ (field path only, no values that could contain texts)."""
    if type(a) is not type(b):
        return f"{path}: type {type(a).__name__} vs {type(b).__name__}"
    if isinstance(a, dict):
        if a.keys() != b.keys():
            return f"{path}: keys {sorted(a.keys() ^ b.keys())}"
        for k in a:
            if a[k] != b[k]:
                return first_difference(a[k], b[k], f"{path}.{k}")
    if isinstance(a, list):
        if len(a) != len(b):
            return f"{path}: length {len(a)} vs {len(b)}"
        for i, (x, y) in enumerate(zip(a, b)):
            if x != y:
                return first_difference(x, y, f"{path}[{i}]")
    return f"{path}: value differs"


class Case:
    def __init__(self, db, pg, spec):
        self.db, self.pg, self.spec = db, pg, spec
        self.pages = self.items = 0
        self.problem = None

    def same(self, mongo, sql, where):
        if self.problem is None and strip(mongo) != strip(sql):
            self.problem = f"{where}: {first_difference(strip(mongo), strip(sql))}"
        return self.problem is None

    def same_boundary(self, mongo_page, sql_page, where):
        if mongo_page["has_more"] and self.problem is None:
            if cursors.position_of(mongo_page["next_cursor"]) != sql_page["position"]:
                self.problem = f"{where}: cursor boundary differs from the SQL boundary"
        return self.problem is None

    def mongo(self, op, **args):
        return ops.run(self.db, op, **args)

    def walk(self, op, args, get_m, get_s, cursor_arg, after_arg, m_cursor=None, s_after=None, max_pages=None):
        """Page by page in both systems from the same boundary until the last page (or max_pages)."""
        while max_pages is None or self.pages < max_pages:
            m = self.mongo(op, **args, **({cursor_arg: m_cursor} if m_cursor else {}))
            s = sql_ops.OPERATIONS[op](self.pg, **args, **({after_arg: s_after} if s_after is not None else {}))
            if not self.same(m.get("status"), s.get("status"), f"page {self.pages + 1} status"):
                return
            if m.get("status") == "not_found":
                return
            mp, sp = get_m(m), get_s(s)
            self.pages += 1
            self.items += len(mp["items"])
            if not (self.same(m, s, f"page {self.pages}") and self.same_boundary(mp, sp, f"page {self.pages}")):
                return
            if not mp["has_more"]:
                return
            m_cursor, s_after = mp["next_cursor"], sp["position"]

    def run(self):
        spec, op, args = self.spec, self.spec["op"], dict(self.spec["args"])
        if spec["expect"] == "error":
            a = self.mongo(op, **args)
            if a.get("status") != "error":
                self.problem = f"expected an error, got {a.get('status', 'a page')}"
            return
        if op in LIST_OPS:
            return self.run_list(op, args)
        m, s = self.mongo(op, **args), sql_ops.OPERATIONS[op](self.pg, **args)
        if op == "text":
            for answer in (m, s):
                if "text" in answer:
                    answer["text"] = hashlib.sha256(answer["text"].encode("utf-8")).hexdigest()
        if not self.same(m, s, "answer"):
            return
        self.pages, self.items = 1, len(m.get("groups", [])) or 1
        if op == "d2" and m.get("status") == "ok":
            self.same_boundary(m["values"], s["values"], "D2 values -> V1")
            self.pages = 0
            self.walk("d2", args, lambda a: a["events"], lambda a: a["events"], "events_cursor", "events_after")
        if op == "k2" and m.get("status") == "ok":
            for name in ("participants", "sources"):
                self.pages = 0
                self.walk("k2", args, lambda a: a[name], lambda a: a[name], f"{name}_cursor", f"{name}_after")

    def run_list(self, op, args):
        spec = self.spec
        get = lambda a: a                       # noqa: E731  (the page is the answer itself)
        if spec["compare"] == "concat":         # one complete SQL list against all MongoDB pages
            full = sql_ops.v2(self.pg, **args, limit=10 ** 7)
            items, cursor = [], None
            while True:
                m = self.mongo(op, **args, **({"cursor": cursor} if cursor else {}))
                items += m["items"]
                self.pages += 1
                if not m["has_more"]:
                    break
                cursor = m["next_cursor"]
            self.items = len(items)
            if self.same(items, full["items"], "all pages joined") and len({i["doc_id"] for i in items}) != len(items):
                self.problem = "a document appears twice"
            return
        m_cursor = s_after = None
        if spec["start_after"] == "after_d2_preview":          # V1 continues the D2 preview
            m_cursor = self.mongo("d2", doc_id=args["doc_id"])["values"]["next_cursor"]
            s_after = sql_ops.v1(self.pg, args["doc_id"], limit=sql_ops.PREVIEW_VALUES)["position"]
        elif spec["start_after"] is not None:                  # deep page: the same boundary in both systems
            first = self.mongo(op, **args)
            m_cursor = cursors.with_position(first["next_cursor"], spec["start_after"])
            s_after = spec["start_after"]
        self.walk(op, args, get, get, "cursor", "after", m_cursor, s_after, spec["max_pages"])
        if spec["expect"] == "ok" and self.pages == 0 and self.problem is None:
            self.problem = "no page read"


def main():
    spec = json.loads((HERE / "test_ids.json").read_text(encoding="utf-8"))
    name_filter = sys.argv[1] if len(sys.argv) > 1 else ""
    db = mongo_db()
    lines, bad = [f"snapshot {spec['source_revision']}, {len(spec['cases'])} cases, "
                  f"not in the source: {spec['absent_in_source']}"], 0
    print(lines[0])
    with pg_connect() as pg:
        pg.execute("SET max_parallel_workers_per_gather = 0")
        for c in spec["cases"]:
            if name_filter not in c["name"]:
                continue
            t = time.perf_counter()
            case = Case(db, pg, c)
            case.run()
            ok = case.problem is None
            bad += not ok
            line = (f"{'OK ' if ok else 'BAD'} {c['name'][:58]:58} {c['expect']:9} pages {case.pages:>6,} "
                    f"items {case.items:>7,} {time.perf_counter() - t:6.1f} s" + ("" if ok else f"  <- {case.problem}"))
            print(line, flush=True)
            lines.append(line)
    lines.append(f"RESULT: {'all cases agree' if not bad else f'{bad} case(s) differ'}")
    print(lines[-1])
    if not name_filter:
        (HERE / "compare_result.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
