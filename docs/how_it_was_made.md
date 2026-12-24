# How I made it, step by step

This document goes through the project in the order in which I worked. For every step it says
what I did, why, and where it is in the code. The same order is in Git, every step has its own commit:
`git log --oneline --reverse`.

```
PostgreSQL (assignment 1)  --step 1-->  helper tables for SQL
          |
          +----------------step 2-->  MongoDB  <--- operations D1 to F2 (folder app, run.py)
                                         |
              step 3: is everything there?   step 4 and 5: is it the same as in SQL?
              step 6: rare cases             step 7: how fast is it?
```

## 0. Looking at the data

First I measured how big things can get (`sql/cardinalities.sql`). Two numbers decided almost everything:
one value can be in 311 773 documents, and one text can have 13.3 MB. From these numbers I made the design
(`docs/design.md`).

## 1. Preparing PostgreSQL: `step1_prepare_postgres.py`

The data from assignment 1 are the source of truth. Two things were missing:

1. **The 14th layer.** Phone records were not a part of assignment 1. The script reads the parquet file of the same
   snapshot and saves 128 rows into `z1.communication_record`. The document is found by the same `file_key`.
2. **The same normalization as in MongoDB.** The assignment wants Unicode NFKC and casefold (`Straße` = `strasse`).
   PostgreSQL has no casefold. So Python normalizes every different text once and saves the pairs
   *original text → normalized text* into the helper table `z3.value_map`. SQL then only joins this table.

The rest is in two SQL files: `sql/helper_tables.sql` and `sql/helper_views.sql`. They create the schema `z3` with
tables of values and three views (`document_card`, `event_card`, `transaction_card`). A view is only a saved SELECT.
The views contain the rules for dates, written in SQL again, not taken from Python. If I made a mistake in Python,
the comparison in step 5 would find it.

## 2. Shared rules: `app/common.py`

Things that everything else needs, from chapter 4 of the assignment:

- `make_id("doc", 12)` → `doc:00000000000000000012`. `make_value_id(type, text)` → `val:` + 16 characters of SHA-256.
- `normalize_text`: remove U+0000 → NFKC → single spaces → casefold, in this order.
- `check_day`: only days from 1900-01-01 to 2026-12-31 can be used. Returns the day or `None`, and the status.
- `date_filter(from, to, undated_only)`: makes the condition for MongoDB and checks the input.
- `money_to_text`: exact decimal number → `"12.50"`. A missing amount stays `None`.
- `make_page` and `read_cursor`: pages, see below.

## 3. Collections: `app/schema.py`

Rules (validators) and indexes, nothing else. A validator is written like a condition in `find()`,
MongoDB then refuses every document that does not match it.

## 4. Import: `step2_import.py`

The import has seven parts. Every part first deletes its collections and then fills them again. So it can be run again
at any time and nothing is there twice.

Most parts work the same way: read one row, make one document from it, save 1 000 documents at once
(function `import_table`). For example one row of `z1.chunk` goes through `make_chunk` and becomes one document
in `chunks`.

**The part `documents`** is the most important. From PostgreSQL comes one row for every document, and with it
two arrays with all its mentions (types and texts). From this one row the import makes three things:

```
row: document 12, mentions: [person, person, location], [Alice Smith, ALICE  SMITH, New York]
        |
        |   count_values: normalize every mention and count the same ones
        |   -> alice smith 2x, new york 1x   (sorted, most mentioned first)
        v
documents    card + first 500 characters + first 10 values
texts        the full text
value_docs   one document for every value: "alice smith|document 12" and "new york|document 12",
             each with a copy of the card
```

When all pairs are in `value_docs`, MongoDB itself computes the summary of every value (function `import_values`):
first it counts documents for every value + dataset + year, then it puts these groups into one document.

The indexes are created at the end, when all documents of the collection are saved. MongoDB then reads the collection
once and makes all its indexes together. It is faster than to update them after every saved document.

The collection `import_info` remembers which snapshot is imported and which part is done.

## 5. Operations: folder `app`

One file for one view: `documents.py` (D1, D2, D3), `values.py` (V1, V2, V3), `events.py` (K1, K2),
`transactions.py` (F1, F2). `run.py` starts one operation from the command line.

All lists are written in the same five steps. This is D1:

```python
query = date_filter(date_from, date_to, undated_only)             # 1. filters
if dataset is not None:
    query["dataset"] = dataset

after = {}                                                        # 2. where the last page ended
if cursor:
    last = read_cursor(db, "d1", query, cursor)
    after = after_date(last["date"], "_id", last["doc_id"])

not_shown = {"preview": 0, "top_values": 0}                       # 3. read 21 documents, only their cards
rows = db.documents.find({"$and": [query, after]}, not_shown).sort([("date", -1), ("_id", 1)]).limit(PAGE + 1)

items = [make_card(row, row["_id"]) for row in rows]              # 4. make the answer
return make_page(db, "d1", query, items, PAGE, ["date", "doc_id"])   # 5. first 20 items, has_more, next_cursor
```

I do not use `skip`. With `skip(200000)` MongoDB would go through 200 000 items and throw them away.
The cursor says after which item the page starts, and the index finds this place directly.

## 6. Is everything imported? `step3_check_import.py`

It compares the number of rows of all 14 layers with the assignment and with PostgreSQL, looks for links to documents
that do not exist, and counts the known problems of the source (for example 637 074 documents without a date).
At the end it prints the size of all collections. Result: `results/step3_check_import.txt`.

## 7. Test IDs: `step4_choose_test_ids.py`

I do not choose any ID by hand. The script finds them by their properties: the document with most values,
a document with exactly 10 values and with 11 values, the most frequent value, a common value (the median),
a document without a date, … Result: `results/test_ids.json`.

## 8. Is it the same as in SQL? `step5_compare_with_sql.py`

For every operation there is an SQL query in the folder `sql` that reads only PostgreSQL. SQL returns the whole list,
MongoDB is read page after page. Both lists must be exactly the same. If a page left out an item or repeated it,
the lists would not be the same. The most frequent value is read completely (311 773 documents, 15 589 pages).

## 9. Rare cases and recovery: `step6_synthetic_tests.py`

The real data have no event that ends before it starts and no chunk without an index. So I made a small test database
with invented rows (`sql/test_data.sql`). They go through the same import and the same operations.
The expected answers are written by hand.

The last test is the recovery from chapter 9: I change one amount and one document in the test database,
run the import of that part two times, and check that everything changed exactly once.

## 10. Benchmark: `step7_benchmark.py`

Only D2 and V2. I wrote the hypothesis first (`docs/benchmark.md`), then I measured.

## Problems that I had to solve

| Problem | Solution |
|---|---|
| the most frequent value has 311 773 documents, an array would be over 16 MiB | one document for every pair (`value_docs`) |
| the order in V2 is by the date of the document, but the pair knows only IDs | the card with the date is copied into the pair |
| MongoDB sorts `null` first, but chunks without an index must be last | helper field `index_missing` |
| MongoDB has no type for a day without time | a day is saved as its midnight, `2005-03-10T00:00:00Z` |
| amounts must be exact | `Decimal128`, never a float |
| mentions of a document that does not exist | they stay in `mentions` with `doc_id: null` and are not counted in `value_docs` |
| after a new import an old cursor could point to a wrong place | every import has a new `import_id`, it is a part of the cursor |
| every index was created separately, so MongoDB read the whole collection again for each of them | one command creates all indexes of a collection |
| my first benchmark was not fair to PostgreSQL (no index on the date) | index `document_day` and a better query |
