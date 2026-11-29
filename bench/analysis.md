# Benchmark: what the measurement shows

Raw data: `results/raw.csv` (every run), `results/summary.json` (environment + statistics),
`results/summary.md` (table), plans: `plans/summary.md` + full plans per case. Hypothesis: `hypothesis.md`.
Measured 2026-11-29, snapshot `133ef9f0…`, schema 1.0.0, both systems 4 CPU / 3 GB in Docker, 10 measured
runs after a separate first run, no timeout and no error in any run.

## Times (median of 10 runs, client time in ms)

| Case | Cardinality | MongoDB | PostgreSQL | PG / Mongo | commands Mongo / PG |
|---|---|---:|---:|---:|---:|
| D2 typical document | 3 values | 4.7 | 3.3 | 0.7× | 3 / 4 |
| D2 most values | 4 200 values | 4.6 | 109.7 | **24×** | 3 / 4 |
| D2 most events | 352 events | 3.4 | 2.5 | 0.7× | 3 / 4 |
| V2 typical history, first page | 46 documents | 3.5 | 2.1 | 0.6× | 3 / 2 |
| V2 most frequent value, first page | 311 773 documents | 5.3 | 1 749.6 | **333×** | 3 / 2 |
| V2 most frequent value, after 10 000 | 311 773 documents | 5.3 | 1 527.8 | **288×** | 3 / 2 |
| V2 most frequent value, after 200 000 | 311 773 documents | 4.9 | 980.3 | **201×** | 3 / 2 |
| *preparation of the cursor after 10 000* | | 8.0 | 1 092.3 | | 2 / 1 |
| *preparation of the cursor after 200 000* | | 93.4 | 1 150.6 | | 2 / 1 |

The answers are the same size in both systems (the same JSON): 724 B – 4.6 kB.
Differences under ~2 ms (the common cases) are **small and unstable**: the maximum of one system often
overlaps the median of the other (`results/summary.md`).

## Hypothesis: confirmed or not

| Expected | Measured | |
|---|---|---|
| V2 large: MongoDB ≥ 100× faster, time independent of depth | 200–333×, MongoDB 4.9–5.3 ms on every depth | confirmed |
| V2 common: both fast, small difference | 3.5 vs 2.1 ms | confirmed; PostgreSQL slightly faster |
| D2 common: small difference | 4.7 vs 3.3 ms | confirmed; PostgreSQL slightly faster |
| D2 most values: MongoDB faster | 24× | confirmed |
| D2 most events: similar | 3.4 vs 2.5 ms | confirmed |

## What the plans explain

**V2, the most frequent value.**
- MongoDB (`find` on `value_docs`): `IXSCAN v2 > FETCH > LIMIT`, **21 index keys and 21 documents**
  for the first page. For a deep page the cursor condition "after (date, doc_id)" becomes three index ranges
  (`SORT_MERGE` of 3 × `IXSCAN v2`), still only 22–23 keys. The index `(value_id, date desc, doc_id)` is
  already in the answer order, so nothing is sorted and the depth does not matter.
- PostgreSQL: `Index Only Scan mention_value_value_doc` (314 168 mentions) → `GroupAggregate` per document
  (311 773) → `Hash Join` with a `Seq Scan` of **all 1 424 673 documents** (the date is in `document`) →
  `Sort` (top-N heapsort) → `Limit 21`. About 2 million rows are read for 21 returned, on every page.
  Deeper pages are a bit faster because the keyset condition drops rows before the sort.
- The planner chooses the sequential scan correctly: 311 773 primary-key look-ups would cost more.
  Without a copy of the date next to the link no index can give the order "date of the document" for one value.

**D2, document with 4 200 values.**
- MongoDB reads one document by `_id` (`EXPRESS_IXSCAN`); the top 10 values are stored in it (`top_values`).
- PostgreSQL: `Index Only Scan mention_value_doc_value` over all mentions of the document, `HashAggregate`
  to 4 200 groups, join with `value`, `Sort` → top 10. 138 ms in the plan.

**Common cases.** Both systems use only primary keys and small index ranges (MongoDB 0–1 ms in the server).
The client time is then mostly round trips: MongoDB sends 3 commands (`build_meta` for the cursor snapshot,
the card, the list), PostgreSQL 2–4 short statements. That is why PostgreSQL is about 1 ms faster there.

**Preparation of the deep cursor** (outside the page time). MongoDB walks the `v2` index with `skip`:
8 ms for 10 000 keys, 93 ms for 200 000 (it grows with the depth; the first run 633 ms read the index from
disk). PostgreSQL needs the same 1.1 s as a page, because it again joins and sorts the whole history.
A user never needs this: the cursor of the previous page already holds the position.

## Answers to the questions of section 8

1. **Where is the whole operation simpler to express?**
   SQL writes the whole logic in one statement (join mentions → documents → document types, CASE for the
   date status, GROUP BY, ORDER BY, LIMIT); nothing is prepared in advance. MongoDB reads simply
   (one `find` with a keyset `$or`, no `$lookup`, no grouping), but only because the build did the joins
   and the grouping (`value_docs`, `top_values` with aggregation pipelines and `$merge`). The answer is put
   together in the client in both (a few lines in Python).

2. **Where is a new filter or another order simpler?** Example: V2 filtered by document type.
   SQL: one more condition `AND t.doc_type_norm = %(type)s`, done (the speed stays the same as now).
   MongoDB: the condition is one line too (`doc_type.norm` is copied in `value_docs`), but to stay fast it
   needs a new index `(value_id, doc_type.norm, date desc, doc_id)`; a field that is *not* copied (e.g. the
   number of pages) would need a change of the build and a rebuild of `value_docs`. Another order (e.g. by
   number of mentions) is one `ORDER BY` in SQL; in MongoDB it is a new index.

3. **Which is faster?** Common case: PostgreSQL by ~1 ms (small, unstable difference; fewer round trips).
   Large case: MongoDB by 24× (D2) and 200–333× (V2), see the plans above.

4. **What made the difference?** Not the query language. It is the **copy of the card** in `value_docs`
   (duplication, extended reference) together with the **index in the answer order** (V2), and the
   **precomputed top 10** (D2). This work moved from reading to the build: `value_docs` 257 s,
   `top_values` 221 s of the 24-minute build.

5. **Recommendation.** For this application (D1 + D2 + V2 = 70 % of the calls, very long value histories)
   the MongoDB model: the common requests are equally fast in both (a few ms), and the large ones stay at
   ~5 ms instead of 0.1–1.7 s. The price:
   - space: `value_docs` 402 MB on disk + 619 MB of indexes; PostgreSQL helper tables 279 MB + 495 MB;
   - preparation: 24 min build (PostgreSQL: `prepare_pg.sql` ~1 min);
   - source fixes: a fixed document card must be copied again into all its `value_docs` (up to 4 200) and
     its `top_values` / the `values` summaries recomputed (`docs/report.md`, recovery). In PostgreSQL a fix
     is one UPDATE and every answer is right at once.

## Scenario change: F2 2 % → 25 %, D2 30 % → 7 %

F2 (monthly financial summary) is computed when it is read in **both** systems: MongoDB with an aggregation
over `transactions` (49 770 documents), PostgreSQL with GROUP BY over `financial_transaction`. Neither model
precomputes it, so F2 gains nothing from the MongoDB design (not benchmarked; in the SQL checks one whole
F2 answer took ~0.2 s for both systems together). D2, which gains only for documents with very many values, now has a small share. V2 (25 %) stays
the main reason for MongoDB, so the recommendation does not change. If F2 should be faster, both systems
could keep a monthly summary; in MongoDB it would be one more `$merge` collection to recompute after a
transaction fix (a source fix of one amount = one month group).
