# Design of the MongoDB model

The most important operations are D1, D2 and V2. They are 70 % of all calls, so the model is made mainly for them.

## 1. Numbers that decided the design

I measured them on the real data before I designed the collections (`sql/cardinalities.sql`).
The limit of one MongoDB document is 16 MiB = 16 777 216 bytes.

| What | Maximum | What it means for the model |
|---|---:|---|
| bytes in the text of one document | 13 315 770 | the text fits into one MongoDB document, but it must not be read in lists |
| documents of one value | 311 773 | this list can never be an array inside one document (it would have 62 MB) |
| different values in one document | 4 200 | D2 can show only the first 10, the rest needs pages |
| chunks of one document | 2 499 (one has up to 1 MB) | chunks need their own collection |
| participants of one event | 35 | small list, it can be inside the event |
| sources of one event | 29 | small list, it can be inside the event |
| events of one document | 352 | the list in D2 needs pages |
| transactions of one document | 254 | pages, the same as in F1 |

## 2. Collections

| Collection | One document is | Documents | Used by |
|---|---|---:|---|
| `documents` | one source document: card, first 500 characters, first 10 values | 1 424 673 | D1, D2 |
| `texts` | the full text of one document | 1 424 673 | full text from D2 |
| `chunks` | one chunk | 2 193 090 | D3 |
| `value_docs` | one pair value + document, with a copy of the card | 4 245 296 | V1, V2 |
| `values` | one value with its exact summary | 328 541 | V2 (header), V3 |
| `events` | one event with its participants and sources | 3 038 | D2, K1, K2 |
| `transactions` | one transaction | 49 770 | F1, F2 |
| `communication_records` | one phone record | 128 | loading by ID |
| `mentions` | one original mention, as it was in the source | 10 629 198 | only kept |
| `persons`, `kg_entities`, `kg_relationships`, `curated_docs`, `provenance_runs`, `provenance_files` | one source row | 1 397 943 | only kept |
| `import_info` | what is imported and in which state | 1 | cursors, check of the import |

### Examples (invented data)

`documents` – everything that D1 and D2 need is here:

```js
{
  _id: "doc:00000000000000000012",
  file_key: "EFTA00000012.pdf",
  dataset: "DataSet1",
  doc_type_raw: "Letter ",             // original
  doc_type: "letter",                  // normalized, D1 filters by it
  date: ISODate("2005-03-10"),         // null when it cannot be used
  date_status: "usable",               // usable, missing, imprecise, unparseable, out_of_window
  date_raw: "March 10, 2005",          // original
  preview: "Dear Bob, ...",            // first 500 characters
  has_more_text: true,
  top_values: [                        // at most 10, most mentioned first
    { value_id: "val:3f2a9c1b7d5e8f04", type: "person", text: "alice smith", mentions: 5 },
    { value_id: "val:91b0c7d2e4a6f813", type: "location", text: "new york", mentions: 2 }
  ],
  has_more_values: false
  // + columns that no operation needs (is_photo, page_number, ...)
}
```

`value_docs` – Alice is mentioned 5 times in document 12. The card is copied from `documents`:

```js
{
  _id: "val:3f2a9c1b7d5e8f04|doc:00000000000000000012",   // one pair can exist only once
  value_id: "val:3f2a9c1b7d5e8f04", type: "person", text: "alice smith",
  doc_id: "doc:00000000000000000012", mentions: 5,
  file_key: "EFTA00000012.pdf", dataset: "DataSet1", doc_type_raw: "Letter ", doc_type: "letter",
  date: ISODate("2005-03-10"), date_status: "usable"
}
```

`values` – the summary of Alice in the whole archive:

```js
{
  _id: "val:3f2a9c1b7d5e8f04", type: "person", text: "alice smith",
  doc_count: 3, mention_count: 9,
  groups: [ { dataset: "DataSet1", year: 2005, docs: 2 }, { dataset: "DataSet2", year: null, docs: 1 } ]
}
```

`events` – participants and sources are inside:

```js
{
  _id: "event:00000000000000000077", headline: "Meeting in New York", type: "meeting",
  start: ISODate("2005-03-08"), start_raw: "2005-03-08",
  end: ISODate("2005-03-10"), end_raw: "2005-03-10",      // the last day of the event
  end_exclusive: ISODate("2005-03-11"),                   // the first day after the event
  interval_state: "valid",                                // valid, undated, invalid_interval
  location: "New York", narrative: "...",
  participants: [ { id: "evp:00000000000000000301", name: "Alice Smith", role: "guest" } ],
  sources: [ { id: "evs:00000000000000000901", file_key: "EFTA00000012.pdf",
               doc_status: "resolved", doc_id: "doc:00000000000000000012" } ]
}
```

`transactions`, `texts`, `chunks`, `mentions` and `import_info`:

```js
{ _id: "txn:00000000000000000005", dataset: "DataSet1", date: ISODate("2005-03-10"), date_status: "usable",
  month: "2005-03", amount: Decimal128("-12.50"), currency: "USD", merchant: "Shop", category: "food",
  file_key: "EFTA00000012.pdf", doc_id: "doc:00000000000000000012", doc_status: "resolved" }

{ _id: "doc:00000000000000000012", text: "Dear Bob, ... the whole text ..." }

{ _id: "chunk:00000000000000000033", doc_id: "doc:00000000000000000012", chunk_index: 0, index_missing: false,
  content: "Dear Bob, ...", char_start: 0, char_end: 1200, token_count: 290 }

{ _id: "mention:00000000000000000044", source_doc_id: "doc:00000000000000000012",
  doc_id: "doc:00000000000000000012", doc_status: "resolved",      // null and "not_found" without a document
  type_raw: "person", text_raw: "Alice  SMITH", value_id: "val:3f2a9c1b7d5e8f04" }

{ _id: "import", import_id: "2026-12-24 03:12:35.123456", source_revision: "133ef9f0...", schema_version: "2.0",
  unicode_version: "16.0.0", parts: { documents: "done in 700 s", chunks: "running" } }
```

### IDs

- `doc:`, `event:`, `txn:`, … + the original number with 20 digits. Document 5 is then never the same as
  event 5, and texts are sorted in the same order as numbers. It is a text, so no number can lose precision.
- A value has no ID in the source. I make it from its type and text: `val:` + the first 16 characters of
  SHA-256. The same value in 16 documents has the same ID, because it is made from the same type and text.
  Step 1 stops with an error if two different values had the same ID (it did not happen).
- 8 values are only in mentions whose document does not exist. No document has them, so they are not in `values`
  and V2 and V3 answer `not_found`. Their mentions stay in `mentions`.

### Normalization of texts

Values and types of documents are changed in this order: remove the character U+0000, Unicode NFKC, one space instead
of any whitespace (none at the ends), Unicode casefold. `Alice` + tab + `SMITH` → `alice smith`, `Straße` → `strasse`.
An empty result is not a value. Python 3.14 has Unicode version 16.0.0, the version is saved in `import_info`.
The original texts stay in `mentions` (`text_raw`) and in the card (`doc_type_raw`).

### Dates

The texts with dates were already parsed in assignment 1 (function `parse_document_date`). SQL and MongoDB use
the same result, nothing is parsed again. The rules were:

1. The day of the week and the time are removed: `Fri 3/15/2005 9:59 PM` → `3/15/2005`.
2. Known formats: `2005-03-15`, `2005/03/15`, `3/15/2005`, `3/15/05`, `March 15, 2005`, `Mar 15 2005`,
   `15 March 2005`, only a month `June 2017`, only a year `2019`. Numbers are read in the US order (month/day).
3. Two dates with `to` or `-` between them are a range.
4. Another format, or a year outside of 1900–2030, is not parsed.

The import makes one day and a status from it. The original text always stays in `date_raw`.

| Result of the parsing | `date_status` | `date` | Documents |
|---|---|---|---:|
| one exact day from 1900-01-01 to 2026-12-31 | `usable` | the day | 748 194 |
| no text | `missing` | null | 637 074 |
| only a month, only a year, or a range | `imprecise` | null, the day is not guessed | 27 286 |
| not parsed | `unparseable` | null | 12 111 |
| one exact day after 2026-12-31 | `out_of_window` | null | 8 |

Dates of transactions and events are always `YYYY-MM-DD` in the source. The date of a transaction is its own date,
not the date of its document. Two phone records have a date without a year (`03-15`), they are `unparseable`.

## 3. How every operation finds its data

In every index there are first the fields that we compare with `=`, then the fields of the required order.
One page is then one continuous piece of the index and nothing has to be sorted.

| Operation | Calls | Collection and index |
|---|---:|---|
| D1 list of documents | 15 % | `documents`: `d1` (date, _id), with a filter `d1_dataset`, `d1_type` or `d1_dataset_type` |
| D2 detail | 30 % | `documents` by `_id`, events by `d2_events` (sources.doc_id, _id) |
| D3 chunks | 5 % | `chunks`: `d3` (doc_id, index_missing, chunk_index, _id) |
| V1 values of a document | 6 % | `value_docs`: `v1` (doc_id, mentions, value_id), with a type `v1_type` |
| V2 documents of a value | 25 % | `value_docs`: `v2` (value_id, date, doc_id), with a dataset `v2_dataset` |
| V3 summary of a value | 8 % | `values` by `_id` |
| K1 calendar | 3 % | `events`: `k1_range` (interval_state, start, _id) or `k1_other` (interval_state, _id) |
| K2 detail of an event | 2 % | `events` by `_id` |
| F1 transactions | 4 % | `transactions`: `f1` (date, _id), for one document `f1_document` (doc_id, date, _id) |
| F2 monthly summary | 2 % | `transactions`, computed when it is called |

MongoDB sorts `null` below every date. In the descending order the documents without a date are therefore
last, exactly as the assignment wants.

## 4. Decisions

### Decision 1: a pair value + document is its own document with a copy of the card

V2 must show the documents of one value from the newest, and one value can have 311 773 documents.

| Alternative | Why not |
|---|---|
| list of documents inside the value | 62 MB for the most frequent value, the limit is 16 MiB. Only with ID, date and number of mentions it is still 24 MB |
| pairs without the copy of the card, and `$lookup` into `documents` | the date is in another collection, so no index has the right order. Every page must join and sort all documents of the value. I tried it: 8 ms for a value with 46 documents, but about 50 seconds for the most frequent value |
| all values inside `documents` with an index on `values.value_id` | possible, and the card would be there only once. But a document would have up to 4 200 values (about 0.5 MB) and D1, D2 and V2 would read them from the disk even when they need only the card. Pages of V1 would be cut out of a long array |

Price: 4.2 million copies of the card, 245 MB on the disk and 665 MB of indexes. When a document is fixed,
its copies must be made again (chapter 6). With the copy every page of V2 needs only a few milliseconds (`docs/benchmark.md`).

### Decision 2: the full text is in its own collection

D1, D2 and V2 never need the full text. `documents` has only the first 500 characters and the information
that there is more. The alternative (text inside `documents`) needs one collection less, but every detail
would read up to 13 MB. The longest text has 13.3 MB, so I do not have to split texts into parts. If a text
over 16 MiB came, MongoDB would refuse it and the import would stop with an error. Nothing is cut silently.

### Decision 3: the first 10 values are stored inside the document

D2 is the most called operation. With the 10 values inside, it needs one query less.
The alternative is to read them from `value_docs` on every call (index `v1`, 11 rows). That is also fast,
but it is one more command for 30 % of calls. The price is 363 MB of data (before compression). The rest
of the values (63 332 documents have more than 10) is read by V1 from `value_docs`. Both come from the same
function of the import, so V1 continues exactly where D2 ended.

### Decision 4: participants and sources are inside the event

There are at most 35 and 29 of them and they do not grow. K2 needs one query instead of three.
The alternative (two more collections, as in PostgreSQL) would be better if one event could have thousands
of sources. K2 still returns pages of 20: MongoDB cuts the arrays, the client does not get all of them.
D2 finds the events of a document by an index on `sources.doc_id`.

### Decision 5: V3 is computed in the import, F2 is computed when it is called

| | V3 | F2 |
|---|---|---|
| rows to read | up to 311 773 pairs | at most 49 770 transactions |
| calls | 8 % | 2 % |
| time if it is computed when it is called | up to 2 seconds (12 seconds when the data are not in the memory) | 0.12 second for all transactions |
| decision | stored in `values`, 4 ms | not stored |
| after a fix in the source | must be computed again | nothing to do, it is always right |

## 5. Compromises between operations

1. **V2 against fixes (D1, D2, V2 show the same card).** V2 is fast because of the copies of the card.
   The same information is then in `documents` and in `value_docs`, and both must be made again after a fix.
   I accept it: the archive is read all the time, but fixed rarely, and the import runs in batches.
2. **V2 against V3.** V2 needs a small page, V3 needs exact numbers for the whole history. One structure
   cannot do both well, so there are two: `value_docs` for pages and `values` for the summary. The price is
   that `values` must always be computed again after `value_docs`. One part of the import does both.
3. **F1 against F2.** One collection is enough for the transactions of one document, for the global list and
   for the monthly summary. F2 is slower than it could be, but a fixed amount is in one place only.

## 6. Source of truth and recovery after a fix

The source of truth is PostgreSQL from assignment 1. Everything in MongoDB can be deleted and made again
by `step2_import.py`. Every part of the import first deletes its collections and then fills them from the
source. It never adds to old numbers, so it can be repeated.

### Case 1: a fix of document metadata (for example a wrong date)

| Question | Answer |
|---|---|
| Source of truth | one row in `z1.document` |
| Copies that are wrong now | the card in `documents` (1 document) and in `value_docs` (one for every value of the document, up to 4 200) |
| Summaries that are wrong now | `groups` in `values`: the number of documents for a dataset and a year, for every value of the document |
| Indexes | `d1…` in `documents`, `v2` and `v2_dataset` in `value_docs` contain the date or the dataset. MongoDB changes them together with the documents |
| Not touched | `texts`, `chunks`, `mentions`, `events`, `transactions`: they have only the ID of the document. The date of a transaction is its own date |
| Recovery | fix the row in PostgreSQL, then `python step2_import.py documents`. It makes `documents`, `texts`, `value_docs` and `values` again |

### Case 2: a fix of the amount of one transaction

| Question | Answer |
|---|---|
| Source of truth | one row in `z1.financial_transaction` |
| Copies that are wrong now | one document in `transactions` |
| Summaries | none, F2 is computed when it is called |
| Indexes | none of them contains the amount |
| Recovery | fix the row in PostgreSQL, then `python step2_import.py transactions` (about 3 seconds) |

**Practical proof:** `step6_synthetic_tests.py` does both cases in a small test database. It adds 12.34 to one
amount and imports two times: the sum in F2 changes by exactly 12.34, the number of transactions stays the
same, and the second import changes nothing. The original database is not changed.

After every import there is a new `import_id`. An old cursor is then refused with an error, because its
position could be wrong in the new data. While a part is being imported, its collections are not complete
(`import_info` says `running`), so the application should not read them at that time.

## 7. Rules that MongoDB itself checks

They are in `app/schema.py`. The server refuses a document that breaks them:

- every `_id` has the right form, one file has only one document (unique index on `file_key`),
- one pair value + document exists only once (the pair is the `_id`),
- a date is there exactly when its status is `usable`,
- a document ID is there exactly when the link has the status `resolved`,
- `top_values` has at most 10 items, an amount is `Decimal128` or null (never a float),
- a value has one of the five supported types.

MongoDB has no foreign keys, so links between collections are checked by `step3_check_import.py`.

## 8. What changed against the first design

The first design from November is in [checkpoint.md](checkpoint.md). The main idea stayed:
`value_docs` with a copy of the card. I changed what was too complicated:

| First version | Now | Why |
|---|---|---|
| a text split into parts, a list of parts in the document | one text = one document in `texts` | the longest text has 13.3 MB, it fits |
| the first 10 values and `value_docs` computed by several aggregations after the import | one pass: one row from PostgreSQL has the document and all its mentions | much less code, and D2 and V1 come from the same place |
| fields inside other fields (`date.value`, `doc_type.norm`) | simple names (`date`, `doc_type`) | shorter queries and indexes |
| long `$jsonSchema` validators | short conditions, the same as in `find()` | easier to read, the important rules are the same |
| 60 files | 8 scripts + 7 small modules | easier to read and to explain |
| PostgreSQL without an index on the date of documents | index `document_day` | without it the comparison was not fair |
