# DBS2 Assignment 3: MongoDB

Author: Mohula Maksym, FIIT STU

The data from assignment 1 (Epstein files, PostgreSQL) are moved to MongoDB. Ten operations (D1 to F2) read them.
Two operations are compared with SQL.

This is the second version. The first one worked, but it was too complicated. So I started again with one goal:
the code must be short and easy to read. The first version is in the Git history (commit `67255bf`).

## What is where

```
step1_prepare_postgres.py    adds the missing layer and helper tables to PostgreSQL
step2_import.py              PostgreSQL -> MongoDB
step3_check_import.py        is everything imported, do all links work
step4_choose_test_ids.py     chooses the test IDs from the data
step5_compare_with_sql.py    compares all ten operations with SQL
step6_synthetic_tests.py     rare cases with invented data, recovery after a fix
step7_benchmark.py           D2 and V2: MongoDB and PostgreSQL
run.py                       runs one operation from the command line

app/common.py                IDs, normalization, dates, money, pages
app/schema.py                rules (validators) and indexes of the collections
app/documents.py             D1, D2, D3
app/values.py                V1, V2, V3
app/events.py                K1, K2
app/transactions.py          F1, F2
sql/                         one SQL query for every checked operation, helper tables
results/                     results of steps 2 to 7
docs/                        documentation
```

## Where to find the parts of the assignment

| What the assignment wants | Where it is |
|---|---|
| what I did and in which order (**start here**) | [docs/how_it_was_made.md](docs/how_it_was_made.md) |
| final model, decisions, alternatives, compromises, recovery after a fix of the source | [docs/design.md](docs/design.md) |
| first design (checkpoint) | [docs/checkpoint.md](docs/checkpoint.md), changes are in chapter 8 of the design |
| operations D1 to F2: what they return, how to run them, their queries | [docs/operations.md](docs/operations.md) |
| migration, indexes and validators | `step2_import.py`, `app/schema.py` |
| independent SQL checks, choice of the test IDs, tests with invented data | `step5_compare_with_sql.py`, `step4_choose_test_ids.py`, `step6_synthetic_tests.py`, `sql/` |
| comparison with PostgreSQL: hypothesis, queries, times, plans, costs, conclusions, versions and hardware | [docs/benchmark.md](docs/benchmark.md) |
| raw measurements and plans | `results/benchmark_runs.csv`, `results/plans/` |
| use of AI and how it was verified | [docs/ai-usage.md](docs/ai-usage.md) |

## How to run it

You need Docker Desktop, Python 3.14 and the PostgreSQL database with the data of assignment 1
(project `dbs2-z1` in the folder next to this one). All commands are for PowerShell in this folder.

**1. Passwords.** Copy the example and write your own passwords into `.env`:

```powershell
Copy-Item .env.example .env
```

**2. Databases.** MongoDB is in this project, PostgreSQL in the project `dbs2-z1`:

```powershell
docker compose up -d
docker compose -f ..\dbs2-z1\docker-compose.yml up -d
```

**3. Python libraries:**

```powershell
py -3.14 -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
```

**4. PostgreSQL gets the same limits as MongoDB** (4 CPU, 3 GB), so that the benchmark is fair. MongoDB has its limits
in `docker-compose.yml`:

```powershell
docker update --cpus 4 --memory 3g --memory-swap 3g dbs2-postgres
docker exec dbs2-postgres psql -U postgres -d dbs2_p1 -c "ALTER SYSTEM SET shared_buffers = '768MB'" -c "ALTER SYSTEM SET effective_cache_size = '2GB'" -c "ALTER SYSTEM SET work_mem = '32MB'" -c "ALTER SYSTEM SET max_parallel_workers_per_gather = 0"
docker restart dbs2-postgres
```

**5. The steps**, one after another:

```powershell
venv\Scripts\python.exe step1_prepare_postgres.py       # 3 minutes
venv\Scripts\python.exe step2_import.py                 # 20 minutes
venv\Scripts\python.exe step3_check_import.py           # 5 minutes
venv\Scripts\python.exe step4_choose_test_ids.py        # half a minute
venv\Scripts\python.exe step5_compare_with_sql.py       # 5 minutes
venv\Scripts\python.exe step6_synthetic_tests.py        # 10 seconds
venv\Scripts\python.exe step7_benchmark.py              # 2 minutes, nothing else should run
```

Steps 4 and 7 write their files into `results` themselves. The other steps only print their result, I saved it like this:

```powershell
venv\Scripts\python.exe step3_check_import.py | Out-File results\step3_check_import.txt -Encoding utf8
```

Every step can be repeated. Step 2 can also import only one part, for example after a fix in the source:

```powershell
venv\Scripts\python.exe step2_import.py transactions
```

**6. One operation.** More examples are in [docs/operations.md](docs/operations.md):

```powershell
venv\Scripts\python.exe run.py d2 --doc doc:00000000000000000476
```
