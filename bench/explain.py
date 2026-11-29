"""Execution plans of every DB command of every benchmark case, outside the timing.

Run (after run_bench.py, never at the same time):
    venv\\Scripts\\python.exe bench\\explain.py     -> bench/plans/<case>.pg.txt, <case>.mongo.json, summary.md

Each case is called once in both systems; the counters keep every command that built the answer.
Then: PostgreSQL EXPLAIN (ANALYZE, BUFFERS) of each SQL statement, MongoDB explain("executionStats")
of each command. summary.md lists per command the access path and the rows / keys / documents read.
"""
import json
import re
import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bench.common import HERE, calls, load_cases, systems  # noqa: E402

OUT = HERE / "plans"


def slug(name):
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


# ------------------------------------------------------------------ MongoDB
def mongo_explain(db, command):
    """explain of one captured command (without the session / driver fields)."""
    command = {k: v for k, v in command.items() if not k.startswith("$") and k not in ("lsid", "maxTimeMS")}
    return db.command({"explain": command, "verbosity": "executionStats"})


def stages(plan):
    """'LIMIT > FETCH > IXSCAN v2' - the winning plan from the top stage down."""
    plan = plan.get("queryPlan", plan)
    names = []
    while plan:
        names.append(plan["stage"] + (f" {plan['indexName']}" if "indexName" in plan else ""))
        inputs = plan.get("inputStages") or ([plan["inputStage"]] if "inputStage" in plan else [])
        if len(inputs) > 1:                             # e.g. SORT_MERGE of several index scans
            names.append(f"{len(inputs)} × ({stages(inputs[0])})")
            break
        plan = inputs[0] if inputs else None
    return " > ".join(names)


def mongo_line(command, explain):
    """'`find` value_docs: LIMIT > … > IXSCAN v2; keys examined 21, …' for one command."""
    if "executionStats" not in explain:                 # aggregate: the plan sits in the first stage
        explain = explain["stages"][0]["$cursor"]
    name = next(iter(command))                          # the first key is the command: find / aggregate
    collection = command[name]
    plan = stages(explain["queryPlanner"]["winningPlan"])
    s = explain["executionStats"]
    return (f"`{name}` {collection}: {plan}; keys examined {s['totalKeysExamined']}, "
            f"documents examined {s['totalDocsExamined']}, returned {s['nReturned']}, {s['executionTimeMillis']} ms")


# ------------------------------------------------------------------ PostgreSQL
def pg_explain(pg, sql, params):
    cur = psycopg.ClientCursor(pg)                      # parameters bound in the client, as text
    cur.execute("EXPLAIN (ANALYZE, BUFFERS) " + sql, params)
    return "\n".join(r[0] for r in cur.fetchall())


def pg_line(plan):
    """'Limit > Sort > Hash Join > …; rows from scans N, T ms' (rows of a node = rows per loop × loops)."""
    nodes, rows_read = [], 0
    for line in plan.splitlines():
        if "(cost=" not in line:
            continue
        nodes.append(line.strip().lstrip("-> ").split("  (")[0])
        actual = re.search(r"actual time=\S+ rows=(\d+) loops=(\d+)", line)    # None = "never executed"
        if "Scan" in line and actual:
            rows_read += int(actual.group(1)) * int(actual.group(2))
    time_ms = re.search(r"Execution Time: ([\d.]+) ms", plan).group(1)
    return f"{' > '.join(nodes[:6])}{' > …' if len(nodes) > 6 else ''}; rows from scans {rows_read}, {time_ms} ms"


def main():
    spec = load_cases()
    db, listener, pg, statements = systems(spec["timeout_s"])
    OUT.mkdir(exist_ok=True)
    lines = ["# Execution plans (outside the timing)", "",
             "One line per DB command of the answer. MongoDB: winning plan, index keys and documents examined. "
             "PostgreSQL: plan nodes from the top, rows produced by the scan nodes. "
             "The full plans are in the files next to this one.", ""]
    for case in spec["cases"]:
        mongo, sql = calls(db, pg, case)
        listener.commands.clear()
        mongo()
        m_commands = list(listener.commands)
        statements.statements.clear()
        sql()
        s_statements = list(statements.statements)

        m_plans = [mongo_explain(db, c) for c in m_commands]
        s_plans = [pg_explain(pg, q, p) for q, p in s_statements]
        name = slug(case["name"])
        (OUT / f"{name}.mongo.json").write_text(json.dumps(m_plans, indent=1, default=str) + "\n", encoding="utf-8")
        (OUT / f"{name}.pg.txt").write_text(
            "\n\n".join(f"-- statement {i + 1}\n{q.strip()}\n-- parameters {p}\n\n{plan}"
                        for i, ((q, p), plan) in enumerate(zip(s_statements, s_plans))) + "\n", encoding="utf-8")
        lines += [f"## {case['name']} ({case['cardinality']})", "",
                  f"MongoDB, {len(m_commands)} commands:", ""]
        lines += [f"- {mongo_line(c, e)}" for c, e in zip(m_commands, m_plans)]
        lines += ["", f"PostgreSQL, {len(s_statements)} statements:", ""]
        lines += [f"- {pg_line(plan)}" for plan in s_plans]
        lines.append("")
        print(case["name"], "done", flush=True)
    (OUT / "summary.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
