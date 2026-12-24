# Benchmark: MongoDB and PostgreSQL

I compare two operations: **D2** (detail of a document) and **V2** (documents of one value).
Together they are 55 % of all calls. Both use the same links between documents and values,
but D2 goes from a document to its values and V2 from a value to its documents.

## 1. Hypothesis

Written on 24 December 2026 before the measurement. When I was preparing the SQL queries, I already
looked at their plans, so for PostgreSQL it is more than a guess.

| Case | What I expect | Why |
|---|---|---|
| D2 common document | both a few ms | both read one document by its ID and a few links |
| D2 document with 4 200 values | MongoDB the same, PostgreSQL a bit slower | MongoDB has the first 10 values stored in the document, PostgreSQL must count the mentions of all 4 200 values |
| D2 document with 352 events | the same | both read 21 events by an index |
| V2 common value (46 documents) | the same | there is almost nothing to sort |
| V2 most frequent value (311 773 documents) | both a few ms | PostgreSQL has an index on the date. It reads documents from the newest one and stops when it has 21 of them. Every fifth document has this value, so it stops very soon |
| V2 after 10 000 and after 200 000 documents | both the same as the first page | the cursor holds the position and both can start there in the index |
| V2 value mostly without dates (5 391 documents) | **MongoDB much faster** | PostgreSQL does not know that these documents have no date. It reads from the newest document and does not find them for a long time |
| V2 most frequent value, simple SQL | **MongoDB much faster** | the simplest SQL joins and sorts all 311 773 documents to return 21 |

The price for MongoDB: the collection `value_docs` has a copy of the document card for every pair
value + document (4.2 million copies). It needs space, a longer import, and after a fix of a document
the copies must be made again.

In the first version of this project PostgreSQL had no index on the date and needed 1.7 s for a page
of V2. That comparison was not fair, so I added the index and wrote a better query (`sql/v2_page.sql`).

## 2. How I measured

- **Notebook:** AMD Ryzen 7 5800H (8 cores, 16 threads), 15.4 GB RAM, NVMe SSD, Windows 11 Home (10.0.26300).
- **Databases:** MongoDB 8.0.4 and PostgreSQL 16.15, both in Docker Desktop 28.4 (WSL 2, together 7.5 GB of memory).
  Each has 4 CPU and 3 GB. MongoDB: cache 1.5 GB. PostgreSQL: `shared_buffers` 768 MB, `effective_cache_size` 2 GB,
  `work_mem` 32 MB, no parallel workers. Nothing runs natively, so both have the same delay of the Docker network.
- **Client:** Python 3.14.7, pymongo 4.20.2, psycopg 3.3.6, on the same notebook.
- **Data:** snapshot `kabasshouse/epstein-data`, revision `133ef9f0a539fafc270cde8fa8638dc38d89968d`, my schema version 2.0.
- **Test IDs** were chosen by `step4_choose_test_ids.py` before the measurement: a common case is the median,
  a large case is the maximum.
- **PostgreSQL** has the tables of assignment 1, indexes for both directions of the link, for events and for the date
  of documents, and fresh statistics (`sql/helper_views.sql`). The normalized values are in helper tables.
  There are no prepared cards or answers.
- **MongoDB** reads only MongoDB.
- First both systems answer once and **the whole answers must be the same**, also the position of the cursor.
  This first run is saved separately. I do not call it a cold cache: before the measurement I emptied the file cache
  of the Docker machine (Windows needed the memory back), but both databases kept their own caches.
- Then every case runs 10 more times in both systems, everything in random order (seed 2026), one request at a time.
- The time is measured in Python: from passing the parameters to the complete answer, with all commands.
- The limit for one request is 30 seconds in both systems.
- The cursor for a deep page is prepared before the measurement. The time to find this place is a separate case.

## 3. The queries side by side

### D2: detail of a document

MongoDB (`app/documents.py`), 2 queries:

```js
db.documents.findOne({_id: docId})        // the card, the preview and the first 10 values are in one document
db.events.find({"sources.doc_id": docId}, {headline: 1}).sort({_id: 1}).limit(21)
```

PostgreSQL, 3 queries (`sql/d2_card.sql`, `sql/d2_values.sql`, `sql/d2_events.sql`), a little shortened:

```sql
SELECT c.*, left(d.full_text, 500) AS preview, length(d.full_text) > 500 AS has_more_text
FROM z3.document_card c JOIN z1.document d ON d.id = c.id
WHERE c.id = :id;

SELECT top.value_id, v.type, v.text, top.mentions                      -- the most mentioned values
FROM (SELECT value_id, count(*) AS mentions
      FROM z3.mention_value WHERE document_id = :id
      GROUP BY value_id ORDER BY mentions DESC, value_id LIMIT 11) top
JOIN z3.value v ON v.value_id = top.value_id
ORDER BY top.mentions DESC, top.value_id;

SELECT z3.make_id('event', e.id) AS event_id, e.headline FROM z1.event e      -- events with this document
WHERE e.id IN (SELECT event_id FROM z1.event_source WHERE document_id = :id)
ORDER BY e.id LIMIT 21;
```

### V2: documents of a value

MongoDB (`app/values.py`), 2 queries. The same for every value and every page:

```js
db.values.findOne({_id: valueId}, {type: 1, text: 1})
db.value_docs.find({value_id: valueId,
                    $or: [{date: {$lt: lastDate}}, {date: lastDate, doc_id: {$gt: lastId}}, {date: null}]})  // only next pages
             .sort({date: -1, doc_id: 1}).limit(21)
```

PostgreSQL, also 2 queries. The first one is simple (type and text of the value). For the page I have two versions.

**Simple SQL** (`sql/v2.sql`): take all documents of the value, join their cards, sort them, return 21.

```sql
SELECT c.*, h.mentions
FROM (SELECT document_id, count(*) AS mentions FROM z3.mention_value WHERE value_id = :value GROUP BY document_id) h
JOIN z3.document_card c ON c.id = h.document_id
ORDER BY c.day DESC NULLS LAST, c.id LIMIT 21;
```

**From the newest document** (`sql/v2_page.sql`): go through the documents in the order of the index on the date
and ask about each of them if the value is in it. Stop after 21 documents. It can also continue after a cursor.
Documents with a date and without a date are two parts, joined by `UNION ALL`:

```sql
SELECT c.id, c.day FROM z3.document_card c
WHERE c.day <= :last_date AND (c.day < :last_date OR c.id > :last_id)
  AND EXISTS (SELECT 1 FROM z3.mention_value m WHERE m.document_id = c.id AND m.value_id = :value)
ORDER BY c.day DESC NULLS LAST, c.id LIMIT 21
```

## 4. Results

Milliseconds: first run / **median** / maximum of 10 runs. All runs were successful, no request reached the limit
of 30 seconds. Commands: MongoDB / PostgreSQL. Answer: size of the complete answer in JSON (in MongoDB 0.1 kB more,
because its cursor is encoded). Every single run is in `results/benchmark_runs.csv`.

| Case | MongoDB | PostgreSQL | Commands | Answer |
|---|---:|---:|---:|---:|
| D2 common document | 20.1 / **5.4** / 7.9 | 24.2 / **8.2** / 11.7 | 2 / 3 | 0.7 kB |
| D2 document with most values | 9.0 / **8.2** / 11.1 | 20.6 / **11.7** / 21.7 | 3 / 3 | 2.0 kB |
| D2 document with most events | 10.2 / **7.4** / 10.6 | 8.2 / **6.9** / 10.0 | 3 / 3 | 3.0 kB |
| V2 common value | 25.5 / **8.4** / 14.3 | 21.2 / **7.1** / 8.9 | 3 / 2 | 4.6 kB |
| V2 common value, simple SQL | 6.9 / **9.3** / 14.0 | 5.5 / **5.8** / 9.0 | 3 / 2 | 4.6 kB |
| V2 value mostly without dates | 17.4 / **9.5** / 12.3 | 10 792 / **3 193** / 3 532 | 3 / 2 | 4.4 kB |
| V2 value mostly without dates, simple SQL | 9.0 / **8.9** / 15.7 | 163 / **32.8** / 50.5 | 3 / 2 | 4.4 kB |
| V2 most frequent value | 21.5 / **7.8** / 9.6 | 7.9 / **9.1** / 13.4 | 3 / 2 | 4.5 kB |
| V2 most frequent value, simple SQL | 9.3 / **9.4** / 12.8 | 2 284 / **2 217** / 2 783 | 3 / 2 | 4.5 kB |
| finding the place after 10000 | 48.8 / **60.7** / 89.5 | 1 519 / **2 280** / 3 289 | 1 / 1 | 0.1 kB |
| V2 most frequent value, after 10000 | 46.0 / **10.2** / 16.6 | 17.7 / **9.6** / 13.7 | 4 / 2 | 4.2 kB |
| finding the place after 200000 | 736 / **966** / 1 495 | 2 828 / **2 812** / 3 909 | 1 / 1 | 0.1 kB |
| V2 most frequent value, after 200000 | 23.5 / **11.5** / 17.3 | 15.0 / **7.5** / 9.4 | 4 / 2 | 4.2 kB |

How to read it:

- In a row with "simple SQL" MongoDB runs exactly the same query as in the row above. The two medians of the same
  query differ by up to 1.6 ms, so **a difference of 2 or 3 ms means nothing**.
- When there is a next page, MongoDB sends one command more: the cursor contains the number of the import, which is read
  from `import_info`. A page after a cursor reads it once more, to check that the cursor is not old.
- "Finding the place" is not a part of the operation, a user has the cursor from the previous page. This query already
  ran once when the cursors were prepared, so its first run was not really the first one.
- Other programs were running on the notebook during this measurement. I ran the whole benchmark several times: on a quiet
  notebook both systems were up to two times faster, but the conclusions were the same. Once Windows even moved a part
  of the memory of Docker to the disk and a few single requests needed 10 to 30 seconds. So the exact numbers are not
  important, the differences of 100 times and more are.

## 5. What the plans say

All plans are in `results/plans`.

**D2, MongoDB.** One document by its `_id` and at most 21 events by the index `d2_events`. In both queries the number
of read index keys, read documents and returned documents is the same. Nothing is read for nothing.

**D2, PostgreSQL.** The card is read by the primary key. For the values it reads all mentions of the document
from an index (4 200 rows for the largest document), makes 4 200 groups and keeps the first 11.
It is more work than in MongoDB, but it takes only about 2 ms.

**V2, MongoDB.** Every page has the same plan: the index `v2` finds the place and reads 21 keys and 21 documents.
Nothing is sorted. On the next pages the three parts of the condition are three places in the same index
(`SORT_MERGE` in the plan), it reads 22 or 23 keys. It does not matter if the value has 46 or 311 773 documents.

**V2, PostgreSQL, from the newest document.** For the most frequent value it finds 21 documents very soon: it reads
57 documents with a date and 466 without a date. For the value whose documents mostly have no date it must read
376 987 documents with a date and 39 610 without a date. PostgreSQL does not know that this plan is bad here: its
statistics say how many documents have a date and how many documents have the value, but not that these two things
are connected.

**V2, PostgreSQL, simple SQL.** It reads all documents of the value and sorts them. For 46 documents it is nothing,
for 5 391 it is 33 ms. For 311 773 it reads the whole table of documents (1 424 673 rows) and needs
2.2 s.

So PostgreSQL has a fast query for every value, but it is not the same query. MongoDB has one query for all values,
because the date is stored next to the value, in one index.

## 6. Costs of the model (not a part of the times above)

From `results/step2_import.txt` and `results/step3_check_import.txt`:

| | MongoDB | PostgreSQL |
|---|---|---|
| preparation | import of everything: 21 minutes | helper tables and indexes for SQL (step 1): 3 minutes |
| all data on the disk | 4 608 MB (14 478 MB before compression) | 7 473 MB in `z1`, 357 MB in `z3` |
| indexes | 1 145 MB | 578 MB in `z1`, 437 MB in `z3` |

What the copies and prepared answers cost in MongoDB:

| | Documents | Data | On the disk | Indexes | Writing |
|---|---:|---:|---:|---:|---:|
| `value_docs`: pairs with a copy of the card | 4 245 296 | 1 388 MB | 245 MB | 665 MB | 100 s |
| `values`: summaries for V3 | 328 541 | 76 MB | 27 MB | 9 MB | 57 s |
| first 10 values inside `documents` | 1 424 673 | 363 MB | together with the document | – | together with the document |

Writing is the time that the MongoDB server needed. Most of the 21 minutes is something else: reading from PostgreSQL
and normalization in Python.

The second price is a fix in the source. In PostgreSQL it is one `UPDATE` and all answers are right. In MongoDB
the part `documents` must be imported again (12 minutes), because the card is copied and the summaries are prepared.

**Small experiments.** I ran these queries by hand, in temporary tables and in a temporary database. The time is the
median of 10 runs, or of 2 or 3 runs for the queries that need seconds. They are not a part of the project,
but they show what the copies are good for:

| Experiment | Time |
|---|---:|
| V2 without the copy of the card (`$lookup` into `documents`, then sort), common value | 8 ms |
| the same, most frequent value | about 50 s |
| V3 computed when it is called, most frequent value (stored summary: 4 ms) | 2.1 s |
| PostgreSQL with the same copy of the date: a table of pairs with the index `(value_id, day DESC NULLS LAST, document_id)`, page of V2 for all three values | 2 ms |
| F2 as it is now: all transactions / one year | 123 ms / 12 ms |
| F2 in PostgreSQL: all transactions | 78 ms |
| F2 with an index that contains all its fields | 73 ms |
| F2 from sums prepared for every day (13 284 documents) | 33 ms |

## 7. Questions from the assignment

**1. Where is the whole operation easier to write?**
D2 is easier in MongoDB: the card, the preview and the values are one document, so one `findOne` is enough, and
the second query is for events. In PostgreSQL it is a join with a view, a subquery with `GROUP BY` and `ORDER BY`,
another join for the texts, and a subquery for the events. It could be one SQL query with JSON functions,
but it would be harder to read. In both cases the client only puts the parts together.
V2 is also easier in MongoDB: a condition, an order and a limit. The simple SQL for the first page is easy too
(a subquery, a join, a sort), but the fast version with a cursor has 26 lines and I had to read plans to write it.
But the difficult part did not disappear. It moved to the import: grouping of mentions, sorting of values and copying
of the card are about 120 lines in `step2_import.py`.

**2. Where is it easier to change something?**
Example: a new filter in V2 by the type of the document. In SQL it is one line, `AND c.doc_type = :type`,
and it works for any column. In MongoDB the condition is also one line, because the type is in the copied card.
But it needs one more index over 4.2 million documents, otherwise MongoDB reads all documents of the value.
And if I wanted a filter by a column that is not in the card (for example `page_number`), I would have to change
the import and run it again. The same with another order, for example by the number of mentions: one changed line in SQL,
one more big index in MongoDB. Changes are easier in PostgreSQL.

**3. Which one is faster and why?**
In common cases nobody is faster. D2 and V2 need 5 to 12 ms in both systems, and differences of 2 or 3 ms are not stable.

- *D2, document with 4 200 values:* MongoDB 8.2 ms, PostgreSQL 11.7 ms. MongoDB has the first 10 values stored,
  PostgreSQL must count all 4 200. The difference is small, because the index gives them very quickly.
- *V2, most frequent value:* the same on the first page and also after 200 000 documents. The size of the history is
  not important, because both systems find the place in an index and read about 21 documents.
- *V2, value mostly without dates:* MongoDB 9.5 ms, PostgreSQL 3.2 s from the newest document, but only 33 ms
  with the simple SQL. For the most frequent value it is the other way round: 9.1 ms and 2.2 s.

So PostgreSQL has a fast query for every value, but not the same one, and the program would have to choose. MongoDB has
one simple query that is good for all values. This stable time is the real advantage, not a faster database.

**4. What makes the difference: language, index, embedding, copies, or work done before?**
Not the language. Both systems use the same kind of index (B-tree) and when they read 21 rows from it, both need a few
milliseconds.
- *Copies (V2)*: this is the main reason. The date is copied to the pair value + document, so one index has the
  condition and also the order. A table with the same copy in PostgreSQL is as fast (see the experiments above).
- *Work done before (D2, V3)*: the first 10 values and the summary are computed in the import.
- *Embedding (K2, events in D2)*: fewer queries, no big effect on the time.
- *Index*: without the index on the date PostgreSQL needed 1.7 s for the first page of the most frequent value in the
  first version of this project. With it, it needs a few milliseconds.

The work moved from reading to the import: grouping of 4.3 million mentions, sorting of values in every document,
copying of the card and the summaries for V3.

**5. What do I recommend?**
MongoDB with this model. The archive is read all the time and fixed rarely, D1, D2 and V2 are 70 % of the calls,
and all of them need only a few milliseconds for every document and every value. The price is acceptable:
910 MB for `value_docs` with its indexes, 21 minutes of import, and 12 minutes after a fix of a document.

I would choose PostgreSQL if the source was fixed often, or if new filters and orders were needed often. And if the
data had to stay in one system, I would copy the date to the pairs also there, because the copy is what makes V2 fast.

## 8. If F2 had 25 % of calls and D2 only 7 %

F2 and V2 would be the two most called operations (25 % each) and D2 would have only 7 %.

**What stays:** `value_docs`, because V2 still has 25 %. The first 10 values inside the document are less important,
but I would leave them: they are made in the same step and nothing has to be computed again only because of them.

**What changes:** now F2 goes through all transactions of the period on every call, up to 123 ms. That is fine for
2 % of the calls, but not for 25 %.

1. First I would add an index with all the fields that F2 needs (date, dataset, month, currency, category, amount).
   MongoDB then does not read the documents at all: 73 ms, and there is no copy that could be wrong.
2. If it was not enough, I would prepare sums for every day, dataset, currency and category: 13 284 documents instead of
   49 770, 33 ms. For every day and not for every month, because the period can start in the middle of a month.

**Price of the second step:** the amount would be in two places. After a fix of one transaction its day must be computed
again, otherwise F2 would show the old sum. The import would do it at the end of the part `transactions`, the same
way as it does `values` after `value_docs`. The decision "F2 is not stored" would then not be true any more.

The recommendation would be weaker, but the same. For F2 itself MongoDB has no advantage (PostgreSQL needs 78 ms without
any preparation), the reason for MongoDB would be only V2.

## 9. Was my hypothesis right?

| Case | Expected | Measured: MongoDB and PostgreSQL | |
|---|---|---|---|
| D2 common document | both a few ms | 5.4 and 8.2 ms | yes |
| D2 document with 4 200 values | PostgreSQL a bit slower | 8.2 and 11.7 ms | yes, a small difference |
| D2 document with 352 events | the same | 7.4 and 6.9 ms | yes |
| V2 common value | the same | 8.4 and 7.1 ms | yes |
| V2 most frequent value | both a few ms | 7.8 and 9.1 ms | yes |
| V2 after 10 000 and after 200 000 | the same as the first page | 10.2 and 9.6 ms; 11.5 and 7.5 ms | yes |
| V2 value mostly without dates | MongoDB much faster | MongoDB 9.5 ms, PostgreSQL 3.2 s | yes, but only against this query |
| V2 most frequent value, simple SQL | MongoDB much faster | MongoDB 9.4 ms, PostgreSQL 2.2 s | yes |

One thing was not in the hypothesis. After the first measurement I asked if PostgreSQL really has no good query for
the value mostly without dates. It has: the simple SQL needs only 33 ms. So I added the simple SQL also for the other
two values and measured everything again. Without this row the result would be unfair to PostgreSQL.

I also saw that MongoDB was a little slower for the document with 352 events. It sent whole events with participants
and narratives, and D2 shows only their headlines. Now it returns only the headline (`{headline: 1}`).
