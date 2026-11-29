# Z3 – final report

Author: Mohula Maksym · Snapshot: `kabasshouse/epstein-data@133ef9f0a539fafc270cde8fa8638dc38d89968d` ·
Schema version: 1.0.0 · Unicode 16.0.0

Where the details are:

| Topic | File |
|---|---|
| design (section 6 of the assignment): collections, sample documents, cardinalities, access paths, decisions with rejected alternatives, trade-offs | `docs/checkpoint.md` |
| how to run everything | `README.md` |
| independent SQL checks, test cases, synthetic tests | `checks/README.md` |
| benchmark: hypothesis, raw times, plans, full analysis | `bench/` (`hypothesis.md`, `results/`, `plans/`, `analysis.md`) |
| use of AI | `docs/ai-usage.md` |

## 1. Environment

| | |
|---|---|
| Notebook | AMD Ryzen 7 5800H (8 cores / 16 threads), 15.4 GB RAM, NVMe SSD, Windows 11 Home (10.0.26300) |
| Docker | Docker Desktop 28.4.0, WSL 2 (Linux 5.15), VM with 16 CPU / 7.5 GB |
| MongoDB | `mongo:8.0.4`, 4 CPU, 3 GB RAM, WiredTiger cache 1.5 GB (`docker-compose.yml`, `.env`) |
| PostgreSQL (Z1) | `postgres:16` (16.15), 4 CPU, 3 GB RAM, `shared_buffers` 768 MB, `effective_cache_size` 2 GB, `work_mem` 32 MB, no parallel workers (`bench/README.md`) |
| Client | Python 3.14.7, pymongo 4.20.2, psycopg 3.3.6, same notebook |

Both databases run in Docker, not natively: the times include the Docker network (localhost port mapping)
in both systems equally. Only one system was loaded at a time.

## 2. Final model and changes since the checkpoint

The model is the one of `docs/checkpoint.md`: 17 collections; the three most frequent operations
(D2 30 %, V2 25 %, D1 15 %) read one indexed range each, without `$lookup`. The main decisions:

1. **Card, full text and chunks apart** – D2 never moves the text (the largest is 13 MB, 79 % of the 16 MiB limit).
2. **`value_docs`: one document per (value, document) with a copy of the document card** (extended
   reference) – V2 reads 21 index keys on any page of a 311 773-document history. Rejected: an array in the
   value (≈ 45 MB, over the limit), buckets (complex keyset paging), a link without the card + `$lookup`.
3. **Work moved to the build:** top 10 values in every document (D2), the V3 summary in `values`;
   F2 stays at read time.
4. **Events embed participants and sources** (≤ 35 / ≤ 29).

Changes during the implementation:

| What | Checkpoint | Final |
|---|---|---|
| 14th layer `communication_records` | missing in Z1 | loaded into Z1 by `scripts/add_communication_records.py` (128 rows, SHA-256 of the shard checked), then migrated like the others |
| number of values | 328 547 (Z1 normalization) | 328 541: the Z3 rule (NFKC + casefold) merges 6 pairs of Z1 groups and splits none (checked in SQL); 8 more values occur only in mentions without a resolved document |
| sizes | estimates | measured (section 3); `value_docs` 1.33 GB of data vs the estimate ~1.4 GB |
| list operations | 1–2 commands | + 1 small read of `build_meta`: the cursor holds the build it belongs to, a cursor of another build is refused |
| schema | 0.1.0, validators planned | 1.0.0: `$jsonSchema` + `$expr` validators on 9 collections (`validationAction: error`) |
| PostgreSQL side | not part of the design | helper tables `z3ref.*` (value identity / normalization, computed by the same Python code) and 7 indexes for the checks and the benchmark (`checks/sql/prepare_pg.sql`) |

## 3. Import and preparation costs

Build `python -m z3.build` (from PostgreSQL Z1, batches of 10 000, drop + rebuild): **24.2 min**.

| Step | s | | Step | s |
|---|---:|---|---|---:|
| PostgreSQL helpers (value map) | 39 | | value_docs | 257 |
| documents + doc_texts | 208 | | values (V3 summaries) | 57 |
| chunks | 169 | | top_values (D2 preview) | 221 |
| mentions | 317 | | events, transactions, comm. records | 5 |
| reference layers | 64 | | indexes (all collections) | 114 |

Sizes (MongoDB, snappy compression; PostgreSQL without compression):

| | data | on disk | indexes |
|---|---:|---:|---:|
| MongoDB, all 17 collections | 14 426 MB | 4 688 MB | 1 149 MB |
| of it `value_docs` (derived copy for V1 / V2) | 1 332 MB | 402 MB | 619 MB |
| of it `values` (derived V3 summaries) | 72 MB | 26 MB | 8 MB |
| PostgreSQL Z1 (`z1`, tables + indexes) | | 7 635 MB | |
| PostgreSQL helpers `z3ref` for checks / benchmark | | 848 MB | |
| extra Z1 indexes (`prepare_pg.sql`) | | | 11 MB |

**Cost of the derived copies:** `value_docs` + `values` + `top_values` = 534 s of the build (37 %) and
1.06 GB on disk with indexes. They are what makes D2 and V2 fast (section 5) and what a source fix must
update (section 6). PostgreSQL needs only `prepare_pg.sql` (≈ 1 min) and answers from the original tables.

## 4. Completeness and correctness

- **Completeness** (`scripts/check_completeness.py` → `checks/completeness_result.txt`): for all 14 layers
  the number of source rows = Z1 rows = MongoDB documents (57 shards, 0 in quarantine), derived counts
  (text parts, linked mentions, pairs, values) and all document references of 9 collections agree.
- **Correctness of D1–F2** (`checks/compare.py` → `checks/compare_result.txt`): **85 of 85 cases** give the
  same whole answer in MongoDB and in an independent SQL implementation over Z1 (`checks/sql_ops.py`):
  all fields, order, `has_more`, counts and sums, and after every page the MongoDB cursor holds the same
  boundary as SQL. Cases are chosen by `checks/select_test_ids.py` from the data (section 7 of the
  assignment: empty results, unknown IDs, missing dates, last incomplete page, ties, many values / chunks,
  small and largest history with deep pages, D2 → V1, events and period boundaries, money, 12 errors).
  The largest V2 history (311 773 documents, 15 589 pages) was walked completely: no document skipped or twice.
- **Synthetic tests**, apart from the source (`checks/synthetic_tests.py`, 10/10): invalid event interval
  (not in the source), period boundaries, zero / negative / missing amounts, half-cent rounding.
- **Not in the source:** an event whose sources are all unresolved, an event without participants.

## 5. MongoDB vs PostgreSQL (D2 and V2)

Hypothesis written before measuring: `bench/hypothesis.md`. Full analysis and the five answers:
`bench/analysis.md`. Plans: `bench/plans/summary.md`.

### The compared queries (simplified; full code `z3/ops.py` and `checks/sql_ops.py`)

**V2 – one page of the documents of a value** (order: usable date desc, undated last, doc id asc)

```js
// MongoDB: 3 commands
values.findOne({_id: v}, {type: 1, text: 1})                      // header
build_meta.findOne({_id: "current"})                                // snapshot for the cursor
value_docs.find({value_id: v, $or: [{date: {$lt: d}}, {date: d, doc_id: {$gt: id}}, {date: null}]},
                {card fields, mentions: 1})
          .sort({date: -1, doc_id: 1}).limit(21)                    // index v2, 21 keys
```

```sql
-- PostgreSQL: 2 statements (header with EXISTS, then the page)
SELECT d.id, <card>, h.mentions
FROM (SELECT document_id, count(*) AS mentions FROM z3ref.mention_value
      WHERE value_id = $v GROUP BY 1) h                             -- all documents of the value
JOIN z1.document d ON d.id = h.document_id
LEFT JOIN z3ref.doc_type_map t ON t.document_type = d.document_type
WHERE (day < $d OR (day = $d AND d.id > $id) OR day IS NULL)        -- day = CASE … (date status rule)
ORDER BY day DESC NULLS LAST, d.id LIMIT 21;
```

**D2 – document detail**

```js
// MongoDB: 3 commands
build_meta.findOne({_id: "current"})
documents.findOne({_id: id}, {card, preview, text_chars, top_values, top_values_has_more})
events.find({"sources.doc_id": id}, {headline: 1}).sort({_id: 1}).limit(21)   // multikey index d2_events
```

```sql
-- PostgreSQL: 4 statements
SELECT <card>, date_raw, left(full_text, 500), length(full_text) FROM z1.document d … WHERE d.id = $id;
SELECT 1 FROM z1.document WHERE id = $id;                -- shared V1 code checks the document (could be dropped)
SELECT value_id, type, text, count(*) AS mentions FROM z3ref.mention_value JOIN z3ref.value …
 WHERE document_id = $id GROUP BY 1, 2, 3 ORDER BY mentions DESC, value_id COLLATE "C" LIMIT 11;
SELECT id, headline FROM z1.event WHERE id IN (SELECT event_id FROM z1.event_source WHERE document_id = $id)
 ORDER BY id LIMIT 21;
```

### Results (median of 10 runs after a separate first run, client time, ms; no timeout)

| Case | MongoDB | PostgreSQL | PG / Mongo |
|---|---:|---:|---:|
| D2 typical document (3 values) | 4.7 | 3.3 | 0.7× (small, unstable) |
| D2 document with 4 200 values | 4.6 | 109.7 | 24× |
| D2 document with 352 events | 3.4 | 2.5 | 0.7× (small, unstable) |
| V2 typical history (46 documents), first page | 3.5 | 2.1 | 0.6× (small, unstable) |
| V2 largest history (311 773), first page | 5.3 | 1 749.6 | 333× |
| V2 largest history, page after 10 000 | 5.3 | 1 527.8 | 288× |
| V2 largest history, page after 200 000 | 4.9 | 980.3 | 201× |

Preparing the deep-page cursor is measured apart: MongoDB 8 ms / 93 ms (index walk with `skip` to
10 000 / 200 000), PostgreSQL ~1.1 s (the same join and sort as a page).

### Conclusions

- **Common cases: no real winner** (both 2–5 ms; PostgreSQL ~1 ms faster because of fewer round trips
  and no snapshot read). **Large cases: MongoDB**, because of the model, not the language: the card copy
  in `value_docs` + an index in the answer order (V2 reads 21 keys instead of joining ~2 million rows)
  and the precomputed top 10 (D2 reads one document instead of grouping 4 200 values).
- **Simpler to write:** the whole logic is in one SQL statement; MongoDB reads are trivial only because the
  build did the joins and grouping. A new filter is one line in SQL; in MongoDB it also needs an index and
  the field must be copied into `value_docs` (otherwise a rebuild).
- **Recommendation:** the MongoDB model for these shares (D1 + D2 + V2 = 70 %, histories up to 311 773
  documents) – at the price of 1 GB of derived copies, a 24-minute build and harder source fixes (section 6).
- **Scenario F2 25 % / D2 7 %:** F2 is computed at read time in both systems over 49 770 transactions,
  so the MongoDB design gives it no advantage. V2 (25 %) still decides, so I would keep the design. If F2
  had to be faster, a monthly summary collection could be added (one more copy to refresh after every
  transaction fix); not needed for 49 770 rows.

## 6. Recovery after a source fix

The source of truth is always **PostgreSQL Z1** (loaded from the fixed snapshot). The fix is made there,
then the MongoDB copies are refreshed in a batch. Every step *sets* values from the source (no increments),
so a repeated run gives the same result. A full rebuild (`python -m z3.build`, 24 min) is always allowed and
always correct; the steps below are the smaller batch refresh.

### Case 1 – document metadata (dataset, document type or date of one document)

| | |
|---|---|
| Source of truth | `z1.document` (the row of that document) |
| Copies | `documents` card (`dataset`, `doc_type`, `date`); the card copy in every `value_docs` of the document |
| Index data | `documents`: d1, d1_dataset, d1_type, d1_dataset_type; `value_docs`: v2, v2_dataset (keys contain date / dataset) – MongoDB updates them with the documents |
| Summaries | `values.groups` (dataset × year) and counts of every value of the document; `top_values` does **not** change (it depends only on mentions) |
| Not affected | events, transactions, communication records (own dates, only a `doc_id` link) |

Procedure: (1) read the fixed row from Z1 and build the card with the build code (`doc_card`);
(2) `documents.updateOne({_id}, {$set: card})`; (3) `value_docs.updateMany({doc_id}, {$set: card fields})`;
(4) run the build pipeline `values_pipeline({value_id: {$in: values of the document}})`, which regroups those
values and replaces their summaries with `$merge`. Measured cost (read part of step 4, outside the model):

| Document | card copies | value summaries | value_docs regrouped | time |
|---|---:|---:|---:|---:|
| typical (3 values) | 3 | 3 | 8 | 0.04 s |
| most values (4 200) | 4 200 | 4 200 | 213 570 | 39.8 s |

A fix of `file_key` is different: it changes which source rows resolve to the document (mentions,
events, transactions) – that needs the full rebuild. In PostgreSQL every metadata fix is one `UPDATE` and
every answer is right at once, because nothing is copied.

### Case 2 – the amount of one transaction

| | |
|---|---|
| Source of truth | `z1.financial_transaction` (one row) |
| Copies | one `transactions` document (`amount`, Decimal128) |
| Index data | none: `f1` / `f1_doc` contain date and doc id, not the amount |
| Summaries | none stored: F1 and F2 are computed when read |

Procedure: `python -m z3.recover transactions` (`z3/recover.py`): every source row replaces its copy by
`_id`, copies of removed rows are deleted; MongoDB reports how many documents really changed.

**Practical proof** (`scripts/recovery_test.py` → `checks/recovery_result.txt`), on test copies only
(`z3test.financial_transaction` copy of the Z1 table, MongoDB database `z3_recovery_test`; the original
source and the working model are not touched; both copies are dropped at the end):

| Step | Result |
|---|---|
| recovery before the fix | 0 of 49 770 modified (the copy equals the source) |
| fix in the test source | `txn:…0004` amount 1.19 → 13.53 (+12.34), F2 group DataSet10 / 2019-06 / USD / other |
| recovery | 1 modified, 0 inserted, 0 deleted |
| F2 | group sum 61.10 → 73.44 (exactly +12.34), count 4 → 4, no other of the 2 239 groups changed |
| F1 | the same 4 transactions, only this amount differs, by exactly 12.34 |
| recovery repeated | 0 modified, F2 unchanged – the difference is not added twice |

Found on the way: copying the collection with an aggregation `$merge` reorders the fields of every
document, so the first test reported all 49 770 as modified (same values, other byte order). The test copy
is now made byte-exact (raw BSON); the build itself always writes the same field order.

## 7. Use of AI

Claude Code helped with the code and the texts; every result was checked by running it (unit tests, the
completeness check, 85 SQL comparison cases, synthetic tests, the recovery test, the plans). Details and my
own decisions: `docs/ai-usage.md`. The scripts print only IDs, counts and field names, never document
texts; `.env` with the passwords is not in Git; the sample documents in the docs are synthetic.
