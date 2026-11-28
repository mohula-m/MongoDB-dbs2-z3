# Independent checks

Expected results come only from SQL over the Z1 database, never from an export of the tested MongoDB model.

| File | What it does |
|---|---|
| `sql/prepare_pg.sql` | PostgreSQL side: `z3ref.value`, `z3ref.mention_value` (normalization result of every resolved mention, not aggregated pairs) and indexes on Z1; run once after the build |
| `sql_ops.py` | the ten operations D1–F2 (+ `text`) written again in SQL over Z1, the same answer format |
| `select_test_ids.py` | picks the test IDs from the data by fixed SQL rules (seed `20261128`), before any benchmark → `test_ids.json` (85 cases) |
| `compare.py` | runs every case in MongoDB and in SQL, compares whole answers page by page and checks that the MongoDB cursor holds the same boundary as SQL → `compare_result.txt` |
| `synthetic_tests.py` | invented events and transactions (invalid interval, period boundaries, zero / negative / missing amounts, rounding) in a scratch DB, kept apart from the source and from the benchmark |
| `completeness_result.txt`, `build_result.txt` | saved output of the build and of `scripts/check_completeness.py` |

Run (after `python -m z3.build`):

```
docker exec -i dbs2-postgres psql -U postgres -d dbs2_p1 < checks/sql/prepare_pg.sql
venv\Scripts\python.exe checks\select_test_ids.py
venv\Scripts\python.exe checks\compare.py            # all cases, ~2.5 h; or a name filter: compare.py "D2 "
venv\Scripts\python.exe checks\synthetic_tests.py
```

Result (snapshot `133ef9f0…`): **85 of 85 cases agree**, 10 of 10 synthetic tests pass.
Not in the source (so tested only synthetically or not at all): an event whose sources are all unresolved,
an event without participants, an event with an invalid interval.

Notes
- Texts are compared by SHA-256; the output has only IDs and field paths, never document texts.
- `V2 largest history, dataset + year` takes ~1.8 h: the SQL check needs 3–9 s per page (it sorts all
  311 773 documents of the value on every page), MongoDB 0.01–0.08 s. Correct but slow; it is a check,
  not the benchmark.
