# Benchmark MongoDB vs PostgreSQL (D2 and V2)

| File | What it is |
|---|---|
| `hypothesis.md` | what I expected and why, written **before** measuring |
| `select_cases.py` → `cases.json` | the 7 cases chosen from cardinalities (median = common, maximum = large) + the deep-page boundaries from SQL |
| `common.py` | both systems with a command counter; a case as two callables (MongoDB `z3/ops.py`, SQL `checks/sql_ops.py`) |
| `run_bench.py` → `results/` | first run apart, 10 measured runs, random order of the systems (seed in `cases.json`), 30 s limit |
| `explain.py` → `plans/` | `EXPLAIN (ANALYZE, BUFFERS)` and `explain("executionStats")` of every command, outside the timing |
| `analysis.md` | what the times and plans mean, answers to the questions of section 8, scenario change |

## Environment (the same for both)

Both run in Docker Desktop (WSL 2) on the same notebook, one at a time, with **4 CPU and 3 GB RAM**:

- MongoDB 8.0.4: limits from `.env` / `docker-compose.yml`, WiredTiger cache 1.5 GB.
- PostgreSQL 16 (the Z1 container) got the same limits and memory settings for its size:

```
docker update --cpus 4 --memory 3g --memory-swap 3g dbs2-postgres
docker exec dbs2-postgres psql -U postgres -d dbs2_p1 -c "ALTER SYSTEM SET shared_buffers = '768MB'" -c "ALTER SYSTEM SET effective_cache_size = '2GB'" -c "ALTER SYSTEM SET work_mem = '32MB'" -c "ALTER SYSTEM SET max_parallel_workers_per_gather = 0"
docker restart dbs2-postgres
```

`max_parallel_workers_per_gather = 0`: the default Docker `/dev/shm` (64 MB) is too small for parallel hash
joins (they fail with "No space left on device"); a MongoDB query also runs on one thread.
Undo: `ALTER SYSTEM RESET ALL` + restart; `docker update` limits disappear when the container is recreated.

`run_bench.py` reads the limits with `docker inspect` and the settings with `SHOW` and stores them in
`results/summary.json`, so a run with other limits is visible.

## Run

```
venv\Scripts\python.exe bench\select_cases.py
venv\Scripts\python.exe bench\run_bench.py
venv\Scripts\python.exe bench\explain.py
```

`run_bench.py` first checks that both systems return the same whole answer for every case and stops
if not. The deep-page cursor is prepared outside the timing; its preparation is measured as two separate
cases (`prepare cursor: …`). Read times and build / preparation costs are never mixed.
