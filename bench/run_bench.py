"""MongoDB vs PostgreSQL: client time of one whole request, D2 and V2 cases of bench/cases.json.

Run:  venv\\Scripts\\python.exe bench\\run_bench.py        -> bench/results/raw.csv, summary.json, summary.md

Per case: the first run of each system is recorded apart ("first"), then 10 measured runs. In every run
the order of the two systems is random from the stored seed; one request at a time, never both at once.
Time = from the call with parameters to the whole answer built in Python (all DB commands included).
The deep-page cursor is prepared outside the timing; its preparation is measured as separate cases.
Before timing, both answers of every case must be equal (otherwise the case stops).
"""
import csv
import json
import platform
import random
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bench.common import (HERE, answer_bytes, calls, load_cases, prepare_mongo, prepare_sql,  # noqa: E402
                          systems)
from checks.compare import first_difference, strip  # noqa: E402

OUT = HERE / "results"


def docker_limits(name):
    out = subprocess.run(["docker", "inspect", name, "--format",
                          "{{.Config.Image}} cpus={{.HostConfig.NanoCpus}} mem={{.HostConfig.Memory}}"],
                         capture_output=True, text=True).stdout.strip()
    image, cpus, mem = out.split()
    return {"image": image, "cpus": int(cpus.split("=")[1]) / 1e9, "mem_gb": int(mem.split("=")[1]) / 2 ** 30}


def environment(db, pg):
    meta = db.build_meta.find_one({"_id": "current"})
    pg_settings = {k: pg.execute(f"SHOW {k}").fetchone()[0]
                   for k in ("server_version", "shared_buffers", "effective_cache_size", "work_mem",
                             "max_parallel_workers_per_gather", "jit", "statement_timeout")}
    return {"measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "source_revision": meta["source_revision"], "schema_version": meta["schema_version"],
            "build_started_at": meta["started_at"].isoformat(),
            "mongo": {**docker_limits("dbs2-mongo"), "version": db.client.server_info()["version"],
                      "wiredtiger_cache_gb": 1.5},
            "postgres": {**docker_limits("dbs2-postgres"), **pg_settings},
            "client": {"python": platform.python_version(), "os": platform.platform()}}


def timed(fn, commands):
    """One request -> (seconds, status, answer, number of DB commands).
    `commands` is the list the command counter of that system appends to."""
    commands.clear()
    start = time.perf_counter()
    try:
        answer = fn()
        status = answer.get("status", "ok")
    except Exception as error:                        # a timeout is not an empty correct answer
        answer = None
        is_timeout = getattr(error, "timeout", False) or isinstance(error, psycopg.errors.QueryCanceled)
        status = "timeout" if is_timeout else f"error {type(error).__name__}"
    seconds = time.perf_counter() - start
    return seconds, status, answer, len(commands)


def summary(times):
    ok = [t for t, s in times if s == "ok"]
    return {"ok": len(ok), "failed": len(times) - len(ok),
            "median_ms": round(statistics.median(ok) * 1000, 2) if ok else None,
            "min_ms": round(min(ok) * 1000, 2) if ok else None,
            "max_ms": round(max(ok) * 1000, 2) if ok else None}


def measure(name, fns, counters, runs, rng, timeout_s, raw):
    """fns / counters: {"mongo": ..., "postgres": ...}. Returns the case summary."""
    result = {"first": {}, "runs": {"mongo": [], "postgres": []}, "commands": {}, "bytes": {}}
    for run in range(runs + 1):
        order = ["mongo", "postgres"]
        rng.shuffle(order)
        for system in order:
            seconds, status, answer, commands = timed(fns[system], counters[system])
            if seconds > timeout_s:
                status = "timeout"
            kind = "first" if run == 0 else "measured"
            size = answer_bytes(answer) if answer is not None else None
            raw.append([name, system, run, kind, f"{seconds:.6f}", status, commands, size])
            if run == 0:
                result["first"][system] = {"ms": round(seconds * 1000, 2), "status": status}
            else:
                result["runs"][system].append((seconds, status))
            result["commands"][system], result["bytes"][system] = commands, size
        if run > 0 and sum(s != "ok" for _, s in result["runs"]["postgres"]) >= 3:
            break                                       # three timeouts: stop (correctness checked apart)
    result["summary"] = {s: summary(result["runs"][s]) for s in ("mongo", "postgres")}
    m, p = result["summary"]["mongo"]["median_ms"], result["summary"]["postgres"]["median_ms"]
    result["postgres_over_mongo"] = round(p / m, 1) if m and p else None
    return result


def main():
    spec = load_cases()
    runs, timeout_s = spec["runs"], spec["timeout_s"]
    rng = random.Random(spec["seed"])
    db, listener, pg, statements = systems(timeout_s)
    counters = {"mongo": listener.commands, "postgres": statements.statements}   # lists of sent commands
    env = environment(db, pg)
    raw, results = [], {}

    for case in spec["cases"]:
        mongo, sql = calls(db, pg, case)
        m, s = mongo(), sql()                          # equal whole answers before any timing
        if m.get("status") != "ok" or strip(m) != strip(s):
            sys.exit(f"{case['name']}: answers differ ({first_difference(strip(m), strip(s))}), not measured")
        results[case["name"]] = {"case": case, **measure(case["name"], {"mongo": mongo, "postgres": sql},
                                                           counters, runs, rng, timeout_s, raw)}
        r = results[case["name"]]
        print(f"{case['name']:42} mongo {r['summary']['mongo']['median_ms']:>9} ms  "
              f"postgres {r['summary']['postgres']['median_ms']:>9} ms  x{r['postgres_over_mongo']}", flush=True)

    for case in spec["cases"]:                          # preparation of the deep cursor, apart from the page
        if case["after"] is None:
            continue
        name = f"prepare cursor: {case['name'].split(', ')[-1]}"
        if prepare_mongo(db, case) != case["after"] or prepare_sql(pg, case) != case["after"]:
            sys.exit(f"{name}: boundary differs from bench/cases.json")
        fns = {"mongo": lambda c=case: {"boundary": prepare_mongo(db, c)},
               "postgres": lambda c=case: {"boundary": prepare_sql(pg, c)}}
        results[name] = {"case": {"name": name, "depth": case["depth"]},
                         **measure(name, fns, counters, runs, rng, timeout_s, raw)}
        r = results[name]
        print(f"{name:42} mongo {r['summary']['mongo']['median_ms']:>9} ms  "
              f"postgres {r['summary']['postgres']['median_ms']:>9} ms", flush=True)

    OUT.mkdir(exist_ok=True)
    with open(OUT / "raw.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["case", "system", "run", "kind", "seconds", "status", "db_commands", "answer_bytes"])
        w.writerows(raw)
    for r in results.values():                          # tuples -> lists for JSON
        r["runs"] = {s: [[round(t, 6), st] for t, st in v] for s, v in r["runs"].items()}
    (OUT / "summary.json").write_text(json.dumps({"environment": env, "results": results}, indent=2,
                                                 ensure_ascii=False) + "\n", encoding="utf-8")
    write_markdown(env, results)


def write_markdown(env, results):
    """results/summary.md: one table row per case and system, then the ratio of the medians."""
    mongo, pg = env["mongo"], env["postgres"]
    lines = ["# Benchmark results", "",
             f"Measured {env['measured_at']}, snapshot `{env['source_revision'][:12]}`, "
             f"schema {env['schema_version']}.",
             f"MongoDB {mongo['version']} ({mongo['cpus']:g} CPU, {mongo['mem_gb']:g} GB), "
             f"PostgreSQL {pg['server_version']} ({pg['cpus']:g} CPU, {pg['mem_gb']:g} GB).",
             "Client time in ms; the first run is apart, then the measured runs.", "",
             "| Case | Cardinality | System | first | median | min | max | ok / failed | DB commands | answer bytes |",
             "|---|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for name, r in results.items():
        for system in ("mongo", "postgres"):
            s = r["summary"][system]
            # the case name and cardinality only in the first of its two rows
            case_name = name if system == "mongo" else ""
            cardinality = r["case"].get("cardinality", "") if system == "mongo" else ""
            lines.append(f"| {case_name} | {cardinality} | {system} | {r['first'][system]['ms']} "
                         f"| {s['median_ms']} | {s['min_ms']} | {s['max_ms']} | {s['ok']} / {s['failed']} "
                         f"| {r['commands'][system]} | {r['bytes'][system]} |")
    lines += ["", "| Case | PostgreSQL median / MongoDB median |", "|---|---:|"]
    for name, r in results.items():
        lines.append(f"| {name} | {r['postgres_over_mongo']}× |")
    (OUT / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
