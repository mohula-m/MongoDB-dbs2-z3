# DBS2 – Z3: MongoDB for the analytic workspace

Author: Mohula Maksym

A MongoDB document model over the whole input of Z1 (`kabasshouse/epstein-data`, revision
`133ef9f0a539fafc270cde8fa8638dc38d89968d`, 14 layers / 57 shards incl. `communication_records`),
the ten operations D1–F2 as scripts, independent SQL checks against the Z1 PostgreSQL database
and a MongoDB vs PostgreSQL comparison of 2–3 operations.

## Project structure

```
dbs2-z3/
├── README.md               this file
├── docker-compose.yml      MongoDB 8.0.4 in Docker (fixed version, limits, healthcheck)
├── .env.example            template of the settings (copy to .env)
├── requirements.txt        Python libraries and versions
├── z3/                     the solution (Python package)
│   ├── config.py           connections to MongoDB and to PostgreSQL Z1, source snapshot
│   ├── normalize.py        text / type normalization (section 4), Unicode version
│   ├── ids.py              logical IDs with namespace, value IDs (SHA-256), collision check
│   ├── dates.py            date window, Z1 -> Z3 date status, period filter [from, to)
│   ├── money.py            exact decimals (Decimal128), '12.30' output
│   ├── cursor.py           keyset cursors bound to filters, order and snapshot
│   ├── results.py          page shape {items, has_more, next_cursor}, not_found, errors
│   ├── schema.py           collections, $jsonSchema validators, indexes, SCHEMA_VERSION
│   ├── build.py            batch, repeatable build PostgreSQL Z1 -> MongoDB (+ build_meta)
│   ├── ops.py              the ten operations D1–F2, command line
│   └── recover.py          recovery after a source fix (batch refresh of the transactions)
├── sql/
│   └── z1_communication_record.sql  the 14th layer as a Z1 table
├── scripts/
│   ├── check_connections.py         both databases answer?
│   ├── add_communication_records.py adds communication_records (128 rows) to the Z1 database
│   ├── check_completeness.py        14 layers source = Z1 = MongoDB, derived counts, document references
│   └── recovery_test.py             proof of the recovery on test copies (one amount fixed)
├── checks/                 independent SQL checks against Z1, test IDs, comparison
├── bench/                  benchmark MongoDB vs PostgreSQL, plans, raw times
├── tests/                  unit tests of the shared rules (no database needed)
└── docs/
    ├── checkpoint.md       design checkpoint (2–4 pages + sample documents)
    ├── report.md           final report
    └── ai-usage.md         use of AI and how its advice was checked
```

Not in Git and not in the ZIP: `.env` (passwords), `venv/`, `data/`, database volumes and dumps.
All commands are run from the **project root** in PowerShell.

## Requirements

- Docker Desktop, Python 3.14
- the Z1 PostgreSQL database (`../dbs2-z1`, `postgres:16`, port 5433) with all layers imported

## First start

```powershell
Copy-Item .env.example .env                      # then put your own passwords into .env
python -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt

docker compose up -d                             # MongoDB
docker compose -f ..\dbs2-z1\docker-compose.yml up -d   # PostgreSQL Z1 (if not running)
docker compose ps                                # wait for: Up ... (healthy)

venv\Scripts\python.exe scripts\check_connections.py
venv\Scripts\python.exe -m pytest -q
```

## Build and operations

```powershell
venv\Scripts\python.exe scripts\add_communication_records.py   # once, and again after every Z1 rebuild
venv\Scripts\python.exe -m z3.build              # drops and rebuilds the MONGO_DB database
venv\Scripts\python.exe scripts\check_completeness.py
venv\Scripts\python.exe -m z3.ops d2 doc:00000000000000012345
venv\Scripts\python.exe -m z3.ops v2 val:9f3a0c1d2e4b5a67 --from 2005-01-01 --to 2006-01-01
venv\Scripts\python.exe -m z3.ops text doc:00000000000000012345
venv\Scripts\python.exe -m z3.ops --help

docker exec -i dbs2-postgres psql -U postgres -d dbs2_p1 < checks/sql/prepare_pg.sql
venv\Scripts\python.exe checks\select_test_ids.py    # test IDs -> checks\test_ids.json
venv\Scripts\python.exe checks\compare.py            # MongoDB vs SQL over Z1 -> checks\compare_result.txt
venv\Scripts\python.exe checks\synthetic_tests.py    # invented events / transactions

venv\Scripts\python.exe bench\select_cases.py        # benchmark cases -> bench\cases.json
venv\Scripts\python.exe bench\run_bench.py           # times -> bench\results\
venv\Scripts\python.exe bench\explain.py             # plans -> bench\plans\

venv\Scripts\python.exe scripts\recovery_test.py     # recovery proof on test copies -> checks\recovery_result.txt
venv\Scripts\python.exe -m z3.recover transactions   # recovery of the real model after a fix in Z1
```

## Shared rules (used by MongoDB and by the SQL checks)

| Rule | Where | Summary |
|---|---|---|
| Logical ID | `z3/ids.py` | `doc:` + 20-digit zero-padded source id; SQL: `'doc:' \|\| lpad(id::text, 20, '0')`, compared with `COLLATE "C"` |
| Value ID | `z3/ids.py` | `val:` + 16 hex of SHA-256(type, U+001F, normalized text); build stops on a collision |
| Normalization | `z3/normalize.py` | remove U+0000 → NFKC → collapse whitespace → casefold; Unicode version stored in `build_meta` |
| Dates | `z3/dates.py` | window 1900-01-01…2026-12-31; statuses usable / missing / imprecise / unparseable / out_of_window, from the Z1 parse result |
| Money | `z3/money.py` | Decimal128, missing ≠ 0, output with two decimal places |
| Cursor | `z3/cursor.py` | position of the last item + fingerprint of operation, filters and snapshot |

## Benchmark environment

Both systems run on the same notebook, one at a time, with the same limits. MongoDB gets them from
`.env` (`MONGO_CPUS`, `MONGO_MEM`, `MONGO_WT_CACHE_GB`). The Z1 PostgreSQL
container gets the same 4 CPU / 3 GB and memory settings for that size (commands in `bench/README.md`).
Measured on AMD Ryzen 7 5800H (16 threads), 15.4 GB RAM, NVMe SSD, Windows 11, Docker Desktop 28.4 (WSL 2).

## Status

- [x] Docker, configuration, shared rules with unit tests
- [x] design checkpoint (`docs/checkpoint.md`)
- [x] `communication_records` added to Z1
- [x] build of all 14 layers, validators, indexes, completeness and reference checks (24 min)
- [x] operations D1–F2 (+ `text` for the full original text), paging walked to the last page
- [x] independent SQL checks: 85 cases MongoDB = SQL over Z1, 10 synthetic tests (`checks/`)
- [x] benchmark D2 + V2 (`bench/`: hypothesis, 7 cases, 10 runs, plans, analysis)
- [x] recovery after a source fix, practical proof (`scripts/recovery_test.py`)
- [x] final report (`docs/report.md`)
