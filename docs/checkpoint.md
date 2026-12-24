> **This is my first design from 28 November 2026.** The assignment asks for it, so it is kept here without changes.
> The final model is in [design.md](design.md), chapter 8 there says what I changed and why.
> The file names mentioned below belong to the first version of the project (commit `67255bf`).

# Z3 – design checkpoint

Author: Mohula Maksym · Snapshot: `kabasshouse/epstein-data@133ef9f0a539fafc270cde8fa8638dc38d89968d` · Schema version: 0.1.0

> **Status:** the checkpoint is not submitted separately (teacher's note); section 6 of the assignment
> still applies, so this design goes into the final report (`docs/report.md`) together with what changed.
> It can be consulted at the seminar before the last week.

The model is built for the call shares of the assignment: **D2 30 %, V2 25 %, D1 15 %** (together 70 %)
are answered by one indexed read each, without `$lookup`. Rare summaries may do more work.
All numbers come from SQL over the Z1 database (`checks/sql/cardinalities.sql`, section 2).

## 1. Collections and sample documents

| Collection | One document = | Embedded | References | Operations | ~Count |
|---|---|---|---|---|---|
| `documents` | document card | preview of the text (500 code points), top 10 values | – | D1, D2 | 1.42 M |
| `doc_texts` | one part of a full text | – | `doc_id` | full text from D2 | ≈ 1.42 M |
| `chunks` | one chunk | – | `doc_id` | D3 | 2.19 M |
| `mentions` | one source mention (all types) | – | `doc_id`, `value_id` or null | completeness, rebuild | 10.6 M |
| `value_docs` | one pair value + document | value type/text, **copy of the document card** | `value_id`, `doc_id` | V1, V2 | 4.2 M |
| `values` | one extracted value | V3 summary (counts, groups dataset × year) | – | V2 header, V3 | 0.33 M |
| `events` | one event | participants (≤ 35), sources (≤ 29) | `sources.doc_id` | K1, K2, events in D2 | 3 038 |
| `transactions` | one transaction | – | `doc_id` | F1, F2 | 49 770 |
| `communication_records` | one phone record | – | `doc_id` | load by source ID | 128 |
| `persons`, `kg_entities`, `kg_relationships`, `curated_docs`, `provenance_runs`, `provenance_files` | one source row (simple reference copy) | – | source IDs | completeness only | 1.4 M in total |
| `build_meta` | one build run | step times and counts | – | snapshot, schema version, state | 1 |

Rules for all collections: `_id` is the logical ID (`doc:` + 20-digit zero-padded source id, see `z3/ids.py`),
a day is a BSON date at 00:00 UTC, **a missing date is stored as `null`**, money is `Decimal128`,
the original text of every converted field stays next to it (`raw`).

Sample documents (synthetic texts, real shape):

```js
// documents
{ _id: "doc:00000000000000012345", file_key: "EFTA00012345", dataset: "DataSet9",
  doc_type: { raw: "E-Mail ", norm: "e-mail" },
  date: { raw: "Fri 3/15/2005 9:59 PM", value: ISODate("2005-03-15"), status: "usable" },
  text_chars: 18412, preview: "From: Alice Smith … (first 500 code points, not normalized)", has_more_text: true,
  top_values: [                                   // max 10, mentions desc, value_id asc
    { value_id: "val:0b7c…", type: "person",   text: "alice smith", mentions: 7 },
    { value_id: "val:91fe…", type: "location", text: "new york",    mentions: 3 } ],
  top_values_has_more: true }

// doc_texts – the text split into parts of at most 1 000 000 code points (≤ 4 MB UTF-8)
{ _id: "doc:00000000000000012345:0000", doc_id: "doc:00000000000000012345", part: 0, text: "From: Alice Smith …" }

// chunks
{ _id: "chunk:00000000000000098765", doc_id: "doc:00000000000000012345", chunk_index: 0, index_missing: false,
  content: "…", char_start: 0, char_end: 1384, token_count: 312 }

// mentions – reference copy of the entities layer; only linked = true rows build value_docs
{ _id: "mention:00000000000004567890", doc_id: "doc:00000000000000012345", doc_ref_status: "resolved",
  type_raw: "person", value_raw: "Alice  SMITH", value_id: "val:0b7c…", linked: true }
{ _id: "mention:00000000000004567891", doc_id: "doc:00000000000000012345", doc_ref_status: "resolved",
  type_raw: "reference_number", value_raw: "A-17/2004", value_id: null, linked: false }

// value_docs – _id is built from both IDs, so a pair can exist only once
{ _id: "val:0b7c…|doc:00000000000000012345", value_id: "val:0b7c…", doc_id: "doc:00000000000000012345",
  type: "person", text: "alice smith", mentions: 7,
  file_key: "EFTA00012345", dataset: "DataSet9", doc_type: { raw: "E-Mail ", norm: "e-mail" },
  date: ISODate("2005-03-15"), date_status: "usable" }        // copy of the D1 card

// values
{ _id: "val:0b7c…", type: "person", text: "alice smith", doc_count: 1284, mention_count: 1302,
  groups: [ { dataset: "DataSet9", year: 2005, docs: 640 },   // dataset asc, year asc, null last
            { dataset: "DataSet9", year: null, docs: 12 } ] }

// events
{ _id: "event:00000000000000000815", headline: "Flight from A to B", type: "flight", track: "…",
  start: { raw: "2002-05-01", value: ISODate("2002-05-01"), status: "usable" },
  end:   { raw: "2002-05-03", value: ISODate("2002-05-03"), status: "usable" },
  interval: "valid", end_exclusive: ISODate("2002-05-04"),   // valid | undated | invalid
  location: "…", narrative: "…",
  participants: [ { id: "evp:00000000000000001201", name: "A. Smith", role: "passenger" } ],     // id asc
  sources: [ { id: "evs:00000000000000004410", file_key: "EFTA00012345",
               status: "resolved", doc_id: "doc:00000000000000012345" },
             { id: "evs:00000000000000004411", file_key: "XYZ-404", status: "not_found", doc_id: null } ] }

// transactions
{ _id: "txn:00000000000000000042", dataset: "DataSet10",
  date: { raw: "2004-11-02", value: ISODate("2004-11-02"), status: "usable" }, month: "2004-11",
  amount: NumberDecimal("-125.50"), currency: "USD", merchant: "…", category: "travel",
  file_key: "EFTA00012345", doc_id: "doc:00000000000000012345", doc_ref_status: "resolved" }

// build_meta
{ _id: "current", source_revision: "133ef9f0…", schema_version: "0.1.0", unicode_version: "16.0.0",
  state: "done", started_at: ISODate("…"), steps: [ { name: "documents", seconds: 210.4, counts: { … } } ] }
```

## 2. Cardinalities and growth limits

Measured on the Z1 database with `checks/sql/cardinalities.sql` (output: `checks/sql/cardinalities_result.txt`).
A value is counted as (type, Z1 `value_norm`); the Z3 normalization (NFKC + casefold) can only merge a few more.
Limit of one MongoDB document: 16 MiB = 16 777 216 BSON bytes.

| What | Max | p99 | Median | Consequence for the model |
|---|---|---|---|---|
| text of one document (UTF-8 bytes) | 13 315 770 | 20 536 | 890 | 49 texts > 1 MiB, the largest is 79 % of the limit: full text lives outside the document card, D2 reads only a stored 500-code-point preview |
| distinct values of one document | 4 200 | 29 | 3 | all values would fit into one document (~4 200 × ~100 B), but D2 needs only 10: embed a top-10 preview, page the rest (V1) from the link collection |
| documents of one value (history) | **311 773** | 108 | 1 | a list of the documents cannot be embedded in the value (~311 k × ~150 B ≈ 45 MB > 16 MiB): separate value–document link collection, one document per pair |
| mentions of a value in one document | 1 175 | 1 | 1 | a counter in the link, not one stored item per mention |
| chunks of one document | 2 499 | 9 | 1 | chunks of the largest documents would not fit next to the text: separate chunk collection; 1 115 documents have no chunks |
| content of one chunk (bytes) | 1 023 600 | 5 522 | 1 384 | one chunk per MongoDB document is safe |
| sources of one event | 29 | 21 | 7 | small and bounded: can be embedded in the event (K2 in one read) |
| participants of one event | 35 | 18 | 1 | small and bounded: can be embedded in the event |
| distinct events of one document | 352 | 325 | 1 | only 374 documents have a resolved event; list for D2 is small |
| transactions of one document | 254 | 71 | 5 | 49 770 transactions in total: own collection, F2 can be computed at read time |
| (dataset, year) groups of one value (V3) | 410 | 17 | 1 | a precomputed V3 summary fits into the value document (~410 × ~50 B) |

Totals: 4 245 300 value–document pairs, 328 547 distinct values, **35 values with more than 10 000 documents**
(V2 deep-page test cases), 52 datasets (3 of them hold 96 % of the documents).

## 3. Access path and indexes per operation

**Keyset pages.** Every list reads `limit + 1` items from an index in the exact answer order; the extra item
only says `has_more`. The cursor stores the sort key of the last item, the next page asks for "strictly after it":

```js
// order: date desc (null last), id asc; cursor = (d, id)
d !== null ? { $or: [ { date: { $lt: d } }, { date: d, _id: { $gt: id } }, { date: null } ] }
           : { date: null, _id: { $gt: id } }
```

MongoDB orders `null` below every date, so in a descending index the undated items are already last
(checked on mongo 8.0.4). Strings without collation compare binary, which the zero-padded IDs need.

| Op | Share | Query (MongoDB) | Index | Read per page |
|---|---|---|---|---|
| D1 | 15 % | `documents.find(filters + keyset).sort({"date.value": -1, _id: 1}).limit(21)` | `{date.value:-1,_id:1}`, `{dataset:1,date.value:-1,_id:1}`, `{doc_type.norm:1,date.value:-1,_id:1}`, `{dataset:1,doc_type.norm:1,date.value:-1,_id:1}` | 21 index keys + 21 documents |
| D2 | 30 % | 1. `documents.findOne({_id})` (card, preview, top 10) · 2. `events.find({"sources.doc_id": id, _id > cursor}, {headline:1}).sort({_id:1}).limit(21)` | `_id`; multikey `{sources.doc_id:1,_id:1}` | 1 document + ≤ 21 events |
| D3 | 5 % | `chunks.find({doc_id} + keyset).sort({index_missing:1, chunk_index:1, _id:1}).limit(11)` | `{doc_id:1,index_missing:1,chunk_index:1,_id:1}` | 11 |
| V1 | 6 % | `value_docs.find({doc_id[, type]} + keyset on (mentions desc, value_id asc)).limit(21)` | `{doc_id:1,mentions:-1,value_id:1}`, `{doc_id:1,type:1,mentions:-1,value_id:1}` | 21 |
| V2 | 25 % | `values.findOne({_id})` (header) + `value_docs.find({value_id[, dataset][, date range or null]} + keyset).sort({date:-1, doc_id:1}).limit(21)` | `{value_id:1,date:-1,doc_id:1}`, `{value_id:1,dataset:1,date:-1,doc_id:1}` | 1 + 21, **also on a deep page** |
| V3 | 8 % | `values.findOne({_id})` – summary precomputed at build | `_id` | 1 |
| K1 | 3 % | range: `events.find({interval:"valid", start.value < to, end_exclusive > from[, type]}).sort({start.value:1,_id:1})`; undated / invalid: `find({interval: mode[, type]}).sort({_id:1})` | `{interval:1,start.value:1,_id:1}`, `{interval:1,type:1,start.value:1,_id:1}`, `{interval:1,_id:1}` | ≤ all events that start before `to` (3 038 in total) |
| K2 | 2 % | one `aggregate` on `events`: `$match {_id}` + `$project` with `$slice($filter(participants, id > cursor), 21)` and the same for sources | `_id` | 1 |
| F1 | 4 % | `transactions.find(filters + keyset).sort({"date.value":-1,_id:1}).limit(21)` | `{doc_id:1,date.value:-1,_id:1}` (from D2), `{date.value:-1,_id:1}` (other filters checked on the fetched rows) | ≤ 49 770 for rare filters |
| F2 | 2 % | `aggregate`: `$match` filters → `$group {dataset, month, currency, category}` with `count`, `known`, `missing`, `$sum amount` → `$sort` with nulls last | `{date.value:-1,_id:1}` for a period; otherwise a collection scan of 49 770 | all matching transactions |

Unique keys: `_id` everywhere; `documents.file_key` unique. Server validators (`$jsonSchema`) check
ID patterns (`^doc:[0-9]{20}$`), date status enums, `Decimal128` amounts, the supported value types and
`mentions ≥ 1` in `value_docs`.

## 4. Source of truth, derived copies and rebuild

The source of truth is the **Z1 PostgreSQL database** (loaded from the fixed Parquet snapshot).
The whole MongoDB database is derived from it by `python -m z3.build`: drop, reload in batches, build
the derived collections, create indexes, record the run in `build_meta`. Inside MongoDB:

| Data | Primary copy in MongoDB | Derived copies / precomputed | Built from | Changes when |
|---|---|---|---|---|
| document metadata | `documents` | card copy in `value_docs`, `groups` in `values` | Z1 `document` | dataset / type / date of a document is fixed |
| document text | `doc_texts` | `preview`, `has_more_text`, `text_chars` in `documents` | Z1 `document.full_text` | text is fixed |
| mentions | `mentions` | `value_docs`, `values`, `top_values` in `documents` | `mentions` + `z3/normalize.py` | mentions or the normalization rule change |
| events | `events` (participants, sources embedded) | `interval`, `end_exclusive` | Z1 `event*` | an event row is fixed |
| transactions | `transactions` | `month` | Z1 `financial_transaction` | a transaction is fixed (F2 has no stored copy) |

Rebuild of one fix (details in the final report):

- **Document metadata fixed** (e.g. date): update `documents`; update the card in all `value_docs` of that document
  (median 3, max 4 200 documents); recompute `groups` of each affected value (one `$group` over its `value_docs`).
  Indexes follow automatically. Events and transactions keep their own dates.
- **Amount of one transaction fixed**: update one `transactions` document. F1 and F2 read it directly,
  nothing else is stored. The repeated run sets the same value, so it cannot add the difference twice.

## 5. Model decisions

### Decision 1 – document boundaries: card, text and chunks apart
- **Chosen:** `documents` holds only the card, a 500-code-point preview and the top 10 values; the full text
  is in `doc_texts` (parts of ≤ 1 M code points); chunks are one document each in `chunks`.
- **Alternatives:** (a) text inside `documents`; (b) chunks embedded in the document; (c) GridFS for long texts.
- **Why:** D2 (30 %) must not move the whole text; with (a) every D1/D2 read pulls up to 13 MB and the largest
  card is at 79 % of the 16 MiB limit. (b) breaks the limit for documents with 2 499 chunks next to their text.
  (c) works but is a second API for a rare read; parts in a normal collection are simpler.
- **Cost:** a second collection and one extra read for the full text; preview duplicated (≤ 2 KB per document).

### Decision 2 – value history as one link document per pair, with a copy of the card (extended reference)
- **Chosen:** `value_docs`, one small document per (value, document), with the D1 card fields copied in.
- **Alternatives:** (a) array of documents in `values` – impossible, 311 773 entries ≈ 45 MB;
  (b) bucket pattern (e.g. 1 000 documents per bucket) – fits the limit, but keyset paging, the dataset filter
  and the date filter inside buckets become complex; (c) link without the card + `$lookup` to `documents`.
- **Why:** V2 is 25 % of calls and must work on deep pages of a 311 773-document history. With the card in the
  link, the filter on dataset and period and the order (date desc, doc id) are all in one index
  `{value_id, dataset, date, doc_id}`, so a page reads 21 index keys whatever its depth. With (c) the dataset /
  period filter is on the other side of the join: a filtered page may scan a large part of the history.
- **Cost:** 4.2 M documents with copied fields (estimate ~1.4 GB before compression, measured after the build)
  plus 4 indexes; a fix of document metadata must also update its `value_docs` (max 4 200).

### Decision 3 – work moved to the build: top 10 values and the V3 summary; F2 left at read time
- **Chosen:** `top_values` in `documents` and `groups` / counts in `values` are computed once at build;
  F2 is a `$group` at read time.
- **Alternatives:** compute the top 10 in D2 from `value_docs` (one more indexed query, also cheap);
  compute V3 at read time with `$group` over the history (up to 311 773 link documents); precompute F2 per month.
- **Why:** D2 is the most frequent call – one read instead of two. V3 at read time costs a scan of the whole
  history for the largest values, precomputed it is one document (max 410 groups ≈ 20 KB). F2 is 2 % of calls
  over only 49 770 transactions; a stored summary would need its own rebuild after every transaction fix, so it
  is not worth it (would change if F2 grew to 25 %, see final report).
- **Cost:** build time and a rebuild of `values` / `top_values` after fixes of mentions or document metadata;
  D2 → V1 continuity depends on the same order rule in the build and in V1 (tested).

### Decision 4 – events embed their participants and sources
- **Chosen:** participants (≤ 35) and sources (≤ 29) are arrays inside the event; D2 finds the events of a
  document through a multikey index on `sources.doc_id`.
- **Alternatives:** separate `event_participants` / `event_sources` collections like in SQL.
- **Why:** bounded and small lists; K2 is one read; an event appears once in D2 even with several sources
  pointing to the same document, so no deduplication is needed.
- **Cost:** paging inside an array needs `$filter` + `$slice` in an aggregation instead of a plain `find`.

## 6. Trade-offs between operations

| Operations | What has to be reconciled | Decision and its cost |
|---|---|---|
| D2, V1, V2 | short preview of a document's values vs documents of one value | Both directions come from the same `value_docs`: index by `doc_id` for V1, by `value_id` for V2. The D2 preview is a precomputed copy of the first V1 page with the same order (mentions desc, value_id asc), so V1 continues after the 10th value with the cursor (mentions, value_id). Cost: two index sets on 4.2 M documents and one more derived copy. |
| V2, V3 | small page vs exact summary of the whole history | V2 reads 21 link documents per page; V3 reads the precomputed summary. Cost: the summary must be rebuilt when a document's dataset or date changes. |
| D1, D2, V2 | the same document metadata read by different paths | D1 and D2 read `documents`, V2 reads the card copy in `value_docs`: no join on the 25 % path. Cost: one metadata fix touches up to 4 201 documents. |
| K1, K2 | calendar selection vs detail with participants and sources | One `events` document serves both; K1 projects only the list fields. Cost: K1 reads small event documents with their arrays (3 038 in total, acceptable). |
| D2, F1, F2 | transactions of one document, global list, monthly summary | One `transactions` collection with an index starting with `doc_id` for the D2 → F1 path; F2 is computed at read time. Cost: rare F1 filters (currency, category) check fetched rows instead of using their own index. |

## 7. Open points before the implementation

- ~~`communication_records` is not in Z1 yet~~ – done: `scripts/add_communication_records.py` (128 rows, all resolved).
- The value counts above use the Z1 normalization. The build with the Z3 rule has **328 541** values with a
  resolved document = 328 547 − 6: NFKC + casefold join 6 pairs of Z1 groups and split none (checked in SQL).
  8 more values (328 549 in `z3ref.value_map`) occur only in mentions whose document is not found. Measured sizes after the build: `checks/build_result.txt`, `checks/completeness_result.txt`.
- Sizes of collections and indexes, and the build time, are estimates here; they are measured after the first build.
