# Hypothesis (written 2026-11-29, before the measurement)

Compared operations: **D2** (document detail) and **V2** (documents of one value). Both use the
document–value links of the same data, but read them in opposite directions: D2 from one document to its
values, V2 from one value to its documents. Together with D1 they make 70 % of the calls (D2 30 %, V2 25 %).

Both systems return the same whole answer (proven in `checks/compare_result.txt`, 85/85 cases):
MongoDB `z3/ops.py`, PostgreSQL `checks/sql_ops.py` over the Z1 tables with the helper tables of
`checks/sql/prepare_pg.sql` (value identity and normalization only, no prepared cards or answers).

## Cases (chosen by `bench/select_cases.py` from cardinalities, before measuring)

| Case | Kind | Why |
|---|---|---|
| D2 typical document | common | the median number of values per document |
| D2 most values | large | 4 200 values: the 10-value preview must be the top 10 of all of them |
| D2 most events | large | 352 related events: the events page goes through the event sources |
| V2 typical history, first page | common | the median history among values with more than one page |
| V2 most frequent value, first page | large | 311 773 documents |
| V2 most frequent value, page after 10 000 | large, deep | required by the assignment |
| V2 most frequent value, page after 200 000 | large, very deep | is the time still independent of the depth? |

## Expected result and why

**V2, large value: MongoDB much faster (≥ 100×), and the time does not grow with the page depth.**
The order is "usable date desc, undated last, doc id asc". In Z1 the date lives in `document`, the link in
`entity_mention`. To find the 20 newest documents of a value, PostgreSQL has to join *all* documents of
the value with their dates and sort them – on every page, also on the first one (≈ 300 000 rows).
In MongoDB `value_docs` holds a copy of the card (extended reference) and the index
`(value_id, date desc, doc_id)` is already in the answer order, so a page reads 21 index keys and 21
documents; the cursor holds the position, so a page after 200 000 costs the same as the first page.

**V2, typical value: both fast (milliseconds), a small difference.** PostgreSQL joins and sorts only a few
dozen rows; the difference is mainly the number of commands and the size of the plan.

**D2, typical document: both fast, small or unstable difference.** Both read one document by its key and a
few links. PostgreSQL needs 4 statements (card, document exists, value preview, events), MongoDB 3–4
commands (snapshot, document, events).

**D2, most values: MongoDB faster.** PostgreSQL must count the mentions of all 4 200 values of the document
to know which 10 are the top 10 (GROUP BY + sort). MongoDB has the top 10 precomputed in the document
(`top_values`), so it reads one document.

**D2, most events: similar.** Both read 21 events through an index on the event source document
(PostgreSQL `event_source_document`, MongoDB `d2_events` on `sources.doc_id`); no precomputation on
either side.

## What the design costs (the price of the expected speed)

- `value_docs`: 4 245 296 documents with a copy of the document card (≈ 6× the number of Z1 documents
  that have values) – disk space and index size, measured separately from read times.
- `top_values` in every document and the `values` summaries: computed at build time (aggregation +
  `$merge`), so a source fix of a document must recompute them (recovery, report section).
- The work moves from reading to building: the build takes ≈ 24 min, PostgreSQL needs only
  `prepare_pg.sql` (≈ 1 min).

## How it is measured

- The same notebook, both in Docker with 4 CPU and 3 GB RAM, one system at a time (`bench/README.md`).
- First run of every case recorded separately (it is not called a cold cache), then 10 measured runs;
  the order of the two systems in every run is random from a stored seed.
- Client time from the call with parameters to the whole answer built in Python, all DB commands
  included; one page for V2, the whole detail for D2. The deep-page cursor is prepared outside the
  timing, its preparation is measured separately.
- Time limit 30 s per request in both systems (PostgreSQL `statement_timeout`, MongoDB `timeoutMS`).
- Saved: every time, median, maximum, number of DB commands, bytes of the whole answer as JSON.
- Plans outside the timing: `EXPLAIN (ANALYZE, BUFFERS)` of every SQL statement of the answer and
  `explain("executionStats")` of every MongoDB command of the answer.
