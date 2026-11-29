"""Shared parts of the benchmark: the two systems with a command counter, the cases as callables.

MongoDB: z3.ops over the Z3 model only. PostgreSQL: checks/sql_ops.py over the Z1 tables.
Both get the same parameters and return the same whole answer (proven in checks/compare_result.txt).
"""
import copy
import json
import sys
from pathlib import Path

from pymongo import monitoring

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from checks import sql_ops  # noqa: E402
from checks.compare import strip  # noqa: E402
from z3 import cursor as cursors, ops  # noqa: E402
from z3.config import mongo_client, mongo_db, pg_connect  # noqa: E402

HERE = Path(__file__).resolve().parent
NOT_COUNTED = {"endSessions", "hello", "isMaster", "ismaster", "ping", "explain", "buildInfo", "serverStatus"}


def load_cases():
    return json.loads((HERE / "cases.json").read_text(encoding="utf-8"))


class MongoCommands(monitoring.CommandListener):
    """Counts (and keeps a copy of) every command the client sends."""
    def __init__(self):
        self.commands = []

    def started(self, event):
        if event.command_name not in NOT_COUNTED and event.command:    # empty = hidden login (auth) command
            self.commands.append(copy.deepcopy(dict(event.command)))

    def succeeded(self, event):
        pass

    def failed(self, event):
        pass


class PgStatements:
    """Counts (and keeps) every SQL statement of sql_ops: they all go through sql_ops.rows."""
    def __init__(self):
        self.statements = []
        self._rows = sql_ops.rows
        sql_ops.rows = self.rows

    def rows(self, pg, sql, params=None):
        self.statements.append((sql, dict(params or {})))
        return self._rows(pg, sql, params)


def systems(timeout_s):
    """Both connections with the same time limit per request."""
    listener = MongoCommands()
    client = mongo_client(event_listeners=[listener], timeoutMS=timeout_s * 1000)
    db = mongo_db(client)
    pg = pg_connect(autocommit=True)
    pg.execute(f"SET statement_timeout = '{timeout_s}s'")
    return db, listener, pg, PgStatements()


def deep_cursor(db, case):
    """MongoDB cursor for the page after the case boundary (prepared outside the timing)."""
    if case["after"] is None:
        return None
    return cursors.encode(case["op"], {"value_id": case["args"]["value_id"]}, ops._snapshot(db),
                          tuple(case["after"]))


def calls(db, pg, case):
    """(mongo(), sql()) - each builds the whole answer of one request in the client."""
    op, args = case["op"], case["args"]
    cursor = deep_cursor(db, case)
    if op == "v2":
        return (lambda: ops.run(db, "v2", **args, **({"cursor": cursor} if cursor else {})),
                lambda: sql_ops.v2(pg, **args, after=case["after"]))
    return (lambda: ops.run(db, op, **args), lambda: sql_ops.OPERATIONS[op](pg, **args))


def answer_bytes(answer):
    """Size of the whole answer in one format for both: JSON (UTF-8) without the physical cursor."""
    return len(json.dumps(strip(answer), ensure_ascii=False, sort_keys=True, default=str).encode("utf-8"))


# ------------------------------------------------------------------ preparation of the deep cursor
def prepare_mongo(db, case):
    """Find the boundary item (the k-th document of the value in the V2 order) and encode the cursor."""
    v, k = case["args"]["value_id"], case["depth"]
    r = (db.value_docs.find({"value_id": v}, {"date": 1, "doc_id": 1})
         .sort([("date", -1), ("doc_id", 1)]).skip(k - 1).limit(1).next())
    position = [ops._day(r["date"]), r["doc_id"]]
    cursors.encode("v2", {"value_id": v}, ops._snapshot(db), tuple(position))
    return position


PREPARE_SQL = f"""SELECT s.day, s.doc_id FROM
                    (SELECT d.id, {sql_ops.CARD}
                     FROM (SELECT DISTINCT document_id FROM z3ref.mention_value WHERE value_id = %(v)s) h
                     JOIN z1.document d ON d.id = h.document_id {sql_ops.DOC_TYPE_JOIN}) s
                  ORDER BY s.day DESC NULLS LAST, s.id OFFSET %(k)s LIMIT 1"""


def prepare_sql(pg, case):
    r = sql_ops.rows(pg, PREPARE_SQL, {"v": case["args"]["value_id"], "k": case["depth"] - 1})[0]
    return [sql_ops.iso(r["day"]), r["doc_id"]]
