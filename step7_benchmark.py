"""Step 7: compares MongoDB and PostgreSQL in the operations D2 and V2.

1. first run of every case in both systems, the whole answers must be the same
2. ten more runs of every case, everything in random order
3. plans of all commands, outside of the measured time

Run:  python step7_benchmark.py          (about 2 minutes, nothing else should run)
Results:  results/benchmark_runs.csv     every single run
          results/benchmark.csv          median, maximum, number of commands, size of the answer
          results/plans/                 plans from both systems
"""
import base64
import csv
import json
import random
import statistics
import time
from pathlib import Path

import psycopg
import pymongo
from bson import json_util
from pymongo import monitoring

from app.check import check, errors, finish
from app.common import connect_mongo, connect_postgres, day_to_text, make_cursor
from app.documents import d2
from app.values import v2
from step5_compare_with_sql import SQL_PARAMETERS, run_sql

RUNS = 10
SEED = 2026                # the random order is always the same
TIME_LIMIT = 30            # seconds for one request, the same in both systems

commands = []              # everything that was sent to the database during the last request


# ------------------------------------------------------------ MongoDB

class CommandList(monitoring.CommandListener):
    """pymongo calls the method started() for every command."""
    def started(self, event):
        commands.append(event.command)

    def succeeded(self, event):
        pass

    def failed(self, event):
        pass


def position_mongo(db, value_id, skip):
    """The last document before a deep page. A user does not need it, the cursor comes from the previous page."""
    row = db.value_docs.find({"value_id": value_id}).sort([("date", -1), ("doc_id", 1)]).skip(skip - 1).limit(1)[0]
    return {"date": day_to_text(row["date"]), "doc_id": row["doc_id"]}


# ------------------------------------------------------------ PostgreSQL

def ask(pg, name, **arguments):
    commands.append((name, arguments))
    return run_sql(pg, name, **arguments)


def make_sql_page(rows, page_size, sort_fields):
    """The same as make_page() in app/common.py, only the cursor is not encoded."""
    has_more = len(rows) > page_size
    items = rows[:page_size]
    next_cursor = {field: items[-1][field] for field in sort_fields} if has_more else None
    return {"items": items, "has_more": has_more, "next_cursor": next_cursor}


def d2_sql(pg, doc_id):
    """The same answer as d2() in app/documents.py: three queries."""
    card = ask(pg, "d2_card", doc_id=doc_id)[0]
    values = ask(pg, "d2_values", doc_id=doc_id)
    events = ask(pg, "d2_events", doc_id=doc_id, limit=21)
    return {**card,
            "values": make_sql_page(values, 10, ["mentions", "value_id"]),
            "events": make_sql_page(events, 20, ["event_id"])}


def v2_sql(pg, value_id, last=None):
    """The same answer as v2() in app/values.py: two queries."""
    if last is None:
        last = {"date": "9999-12-31", "doc_id": "doc:0"}          # first page: before all documents
    value = ask(pg, "v2_value", value_id=value_id)[0]
    rows = ask(pg, "v2_page", value_id=value_id, last_date=last["date"], last_id=last["doc_id"])
    return {**value, **make_sql_page(rows, 20, ["date", "doc_id"])}


def v2_simple_sql(pg, value_id):
    """The first page with the simplest query: join everything, sort everything, take 21 rows."""
    value = ask(pg, "v2_value", value_id=value_id)[0]
    rows = ask(pg, "v2", value_id=value_id, limit=21)
    return {**value, **make_sql_page(rows, 20, ["date", "doc_id"])}


def position_sql(pg, value_id, skip):
    row = ask(pg, "v2", value_id=value_id, limit=1, skip=skip - 1)[0]
    return {"date": row["date"], "doc_id": row["doc_id"]}


# ------------------------------------------------------------ cases

def make_cases(db, pg, ids):
    """Name, function and arguments for MongoDB, function and arguments for PostgreSQL."""
    cases = []
    for name, doc_id in [("D2 common document", ids["doc_common"]),
                         ("D2 document with most values", ids["doc_most_values"]),
                         ("D2 document with most events", ids["doc_most_events"])]:
        cases.append((name, d2, {"doc_id": doc_id}, d2_sql, {"doc_id": doc_id}))

    # the first page of V2 has two SQL versions, because none of them is good for all values
    for name, value_id in [("V2 common value", ids["value_common"]),
                           ("V2 value mostly without dates", ids["value_undated"]),
                           ("V2 most frequent value", ids["value_most_docs"])]:
        value = {"value_id": value_id}
        cases.append((name, v2, value, v2_sql, value))
        cases.append((f"{name}, simple SQL", v2, value, v2_simple_sql, value))

    most = {"value_id": ids["value_most_docs"]}
    for skip in [10000, 200000]:
        place = {**most, "skip": skip}
        cases.append((f"finding the place after {skip}", position_mongo, place, position_sql, place))
        # the cursors for the deep pages are prepared here, outside of the measured time
        cursor = make_cursor(db, "v2", most, position_mongo(db, **place))
        cases.append((f"V2 most frequent value, after {skip}", v2, {**most, "cursor": cursor},
                      v2_sql, {**most, "last": position_sql(pg, **place)}))
    return cases


# ------------------------------------------------------------ measuring

def measure(function, connection, arguments):
    """Client time: from passing the parameters to the complete answer in Python."""
    commands.clear()
    start = time.perf_counter()
    try:
        with pymongo.timeout(TIME_LIMIT):
            answer = function(connection, **arguments)
    except (pymongo.errors.PyMongoError, psycopg.errors.QueryCanceled):
        answer = None                                              # time limit
    return answer, (time.perf_counter() - start) * 1000


def open_cursors(answer):
    """A MongoDB cursor is encoded. We decode it to see that it has the same position as in SQL."""
    for part in [answer, answer.get("values"), answer.get("events")]:
        if part and part.get("next_cursor"):
            part["next_cursor"] = json.loads(base64.urlsafe_b64decode(part["next_cursor"]))[3]
    return answer


def run_all(cases, db, pg):
    runs = []                                                      # one line for every run

    def run_once(case, system, number):
        name, mongo_function, mongo_arguments, sql_function, sql_arguments = case
        if system == "MongoDB":
            answer, milliseconds = measure(mongo_function, db, mongo_arguments)
        else:
            answer, milliseconds = measure(sql_function, pg, sql_arguments)
        size = len(json.dumps(answer, ensure_ascii=False).encode())
        runs.append([name, system, number, answer is not None, round(milliseconds, 2), len(commands), size])
        return answer

    print("first run, both answers must be the same")
    for case in cases:
        mongo_answer = run_once(case, "MongoDB", 0)
        sql_answer = run_once(case, "PostgreSQL", 0)
        check(case[0], open_cursors(mongo_answer), sql_answer)
    if errors:
        finish()

    plan = [(case, system, number) for case in cases for system in ["MongoDB", "PostgreSQL"]
            for number in range(1, RUNS + 1)]
    random.Random(SEED).shuffle(plan)
    for case, system, number in plan:
        run_once(case, system, number)
    return runs


def save_results(cases, runs):
    with open("results/benchmark_runs.csv", "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["case", "system", "run (0 = first)", "successful", "ms", "commands", "bytes"])
        writer.writerows(runs)

    with open("results/benchmark.csv", "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["case", "system", "first ms", "median ms", "max ms", "successful", "commands", "bytes"])
        print(f"\n{'milliseconds':40}{'system':12}{'first':>9}{'median':>9}{'max':>9}{'commands':>10}{'bytes':>8}")
        for case in cases:
            for system in ["MongoDB", "PostgreSQL"]:
                mine = [run for run in runs if run[0] == case[0] and run[1] == system]
                times = [run[4] for run in mine if run[2] > 0 and run[3]]      # only successful runs
                first, count, size = mine[0][4], mine[0][5], mine[0][6]
                median, maximum = round(statistics.median(times), 2), max(times)
                writer.writerow([case[0], system, first, median, maximum, f"{len(times)}/{RUNS}", count, size])
                print(f"{case[0]:40}{system:12}{first:>9}{median:>9}{maximum:>9}{count:>10}{size:>8}")


def save_plans(cases, db, pg):
    """Runs every case once more and asks both systems how they executed its commands."""
    folder = Path("results/plans")
    folder.mkdir(exist_ok=True)
    for name, mongo_function, mongo_arguments, sql_function, sql_arguments in cases:
        file_name = name.lower().replace(",", "").replace(" ", "_")

        measure(mongo_function, db, mongo_arguments)
        plans = []
        for command in list(commands):
            command = {key: command[key] for key in command if key not in ["lsid", "$db", "maxTimeMS"]}
            plans.append(db.command("explain", command, verbosity="executionStats"))
        text = json_util.dumps(plans, indent=1)
        (folder / f"{file_name}_mongodb.json").write_text(text, encoding="utf-8")

        measure(sql_function, pg, sql_arguments)
        lines = []
        for query, arguments in list(commands):
            sql = Path(f"sql/{query}.sql").read_text(encoding="utf-8")
            parameters = {**dict.fromkeys(SQL_PARAMETERS), "undated_only": False, **arguments}
            lines.append(f"---------- sql/{query}.sql")
            for row in pg.execute("EXPLAIN (ANALYZE, BUFFERS) " + sql, parameters):
                lines.append(row["QUERY PLAN"])
        (folder / f"{file_name}_postgresql.txt").write_text("\n".join(lines), encoding="utf-8")


def main():
    monitoring.register(CommandList())
    db = connect_mongo()
    pg = connect_postgres()
    pg.autocommit = True
    pg.prepare_threshold = None                    # every query gets a plan for its own parameters
    pg.execute(f"SET statement_timeout = '{TIME_LIMIT}s'")

    ids = json.loads(Path("results/test_ids.json").read_text(encoding="utf-8"))
    cases = make_cases(db, pg, ids)
    runs = run_all(cases, db, pg)
    save_results(cases, runs)
    save_plans(cases, db, pg)
    finish()


if __name__ == "__main__":
    main()
