# Operations D1 to F2

All commands are run from the project folder in PowerShell. The answer is printed as JSON.
It is read only from MongoDB. The code is in the folder `app`, one file for one view.

## Rules that are the same for all operations

**Pages.** A list returns 20 items (D3 returns 10) and two more fields: `has_more` and `next_cursor`.
For the next page run the same command with the same filters and add `--cursor <next_cursor>`:

```powershell
$page = venv\Scripts\python.exe run.py d1 | Out-String | ConvertFrom-Json
venv\Scripts\python.exe run.py d1 --cursor $page.next_cursor
```

**How a page is made** (function `make_page` in `app/common.py`). The query asks for 21 items. If all 21 come,
a next page exists. The item number 21 is not shown.

**What a cursor is.** A bookmark. It remembers the last item of the page, for example
`{"date": "2005-03-10", "doc_id": "doc:…12"}`, and the operation, the filters and the import it belongs to.
It is encoded as one text so that it can be copied. The next page asks MongoDB for the items *after* this one,
and an index finds the place directly. So the page after 200 000 documents is as fast as the first one.
A cursor from another operation, with other filters or from before a new import is refused with an error.

**Period.** `--from A --to B`: the day A belongs to the period, the day B does not.
`--undated-only` returns only items without a usable date. It cannot be used together with a period.

**Answers without data.** An ID that does not exist: `{"status": "not_found"}`. A wrong input:
`{"status": "error", "error": "…"}`. A document that exists but has no items: an empty list.

## D1: list of documents

The newest documents are first, documents without a usable date are last, equal dates are sorted by ID.
Filters: dataset, type of the document (it is normalized, so `" IMESSAGE "` is the same as `imessage`), period.
Every item is a card: `doc_id`, `file_key`, `dataset`, `doc_type_raw`, `doc_type`, `date`, `date_status`.

```powershell
venv\Scripts\python.exe run.py d1 --dataset DataSet10 --doc-type imessage
```

```powershell
venv\Scripts\python.exe run.py d1 --from 2002-05-31 --to 2002-06-01
```

```js
db.documents.find({dataset: "DataSet10", doc_type: "imessage"}, {preview: 0, top_values: 0})
            .sort({date: -1, _id: 1}).limit(21)
```

The next page adds this condition (function `after_date`). It has three parts, because after the last document
there can be older documents, documents from the same day with a bigger ID, and documents without a date:

```js
{$or: [{date: {$lt: lastDate}}, {date: lastDate, _id: {$gt: lastId}}, {date: null}]}
```

## D2: detail of a document

The card, the original date, the first 500 characters of the text, the 10 most mentioned values
and the first 20 events that have this document as a source.

```powershell
venv\Scripts\python.exe run.py d2 --doc doc:00000000000000001928
```

```js
db.documents.findOne({_id: "doc:…"})                                        // card, preview and top_values
db.events.find({"sources.doc_id": "doc:…"}, {headline: 1}).sort({_id: 1}).limit(21)    // events
```

There are two cursors in the answer. `values.next_cursor` belongs to V1, `events.next_cursor` belongs to D2:

```powershell
$detail = venv\Scripts\python.exe run.py d2 --doc doc:00000000000000001928 | Out-String | ConvertFrom-Json
venv\Scripts\python.exe run.py v1 --doc doc:00000000000000001928 --cursor $detail.values.next_cursor
```

```powershell
$detail = venv\Scripts\python.exe run.py d2 --doc doc:00000000000000932816 | Out-String | ConvertFrom-Json
venv\Scripts\python.exe run.py d2 --doc doc:00000000000000932816 --events-cursor $detail.events.next_cursor
```

**Full text** is loaded separately from the collection `texts`:

```powershell
venv\Scripts\python.exe run.py text --doc doc:00000000000000001928
```

From the detail you can also open the chunks (`d3 --doc …`) and the transactions (`f1 --doc …`).

## D3: chunks of a document

10 chunks on a page with the whole content, sorted by `chunk_index`. Chunks without an index are last.
MongoDB sorts `null` first, so there is a helper field `index_missing` (false or true) in front of the index.

```powershell
venv\Scripts\python.exe run.py d3 --doc doc:00000000000000011682
```

```js
db.chunks.find({doc_id: "doc:…"}).sort({index_missing: 1, chunk_index: 1, _id: 1}).limit(11)
```

## V1: values of a document

All persons, organizations, locations, e-mail addresses and phone numbers in one document, the most mentioned
first. The order is the same as in D2, so V1 continues after the 10 values from the detail.

```powershell
venv\Scripts\python.exe run.py v1 --doc doc:00000000000001433609 --value-type person
```

```js
db.value_docs.find({doc_id: "doc:…", type: "person"}).sort({mentions: -1, value_id: 1}).limit(21)
```

## V2: documents of a value

First the ID, type and text of the value, then a page of cards as in D1, and in every card the number of mentions
in that document. Filters: dataset, period.

```powershell
venv\Scripts\python.exe run.py v2 --value val:030874a4e5e919e9
```

```powershell
venv\Scripts\python.exe run.py v2 --value val:1b2ba7f06d9b7316 --dataset DataSet10 --from 2011-01-01 --to 2012-01-01
```

```js
db.values.findOne({_id: "val:…"}, {type: 1, text: 1})                                  // the value itself
db.value_docs.find({value_id: "val:…"}).sort({date: -1, doc_id: 1}).limit(21)          // its documents
```

## V3: summary of a value

The exact number of documents and mentions in the whole archive, and the number of documents for every dataset
and year. The unknown year is last. All groups are returned at once (there are at most 410 of them).
The summary was computed during the import, so this is only one `findOne` in `values`.

```powershell
venv\Scripts\python.exe run.py v3 --value val:1b2ba7f06d9b7316
```

## K1: events in a period

Three modes:

- `range`: events that touch the period, also when they started before it. At most 31 days.
- `undated`: events without a usable start.
- `invalid_interval`: events that end before they start, or whose end cannot be used. The source has no such
  event, so this mode returns an empty list. It is tested with invented data in step 6.

```powershell
venv\Scripts\python.exe run.py k1 --mode range --from 2013-12-01 --to 2014-01-01 --event-type meeting
```

```powershell
venv\Scripts\python.exe run.py k1 --mode undated
```

The end of an event is its last day. The import therefore stores also `end_exclusive` = the day after the end
(or the day after the start, if there is no end). An event touches the period when it starts before the end of
the period and `end_exclusive` is after the beginning of the period:

```js
db.events.find({interval_state: "valid", start: {$lt: to}, end_exclusive: {$gt: from}},
               {narrative: 0, participants: 0, sources: 0}).sort({start: 1, _id: 1}).limit(21)
```

## K2: detail of an event

The fields from K1, the original dates, the narrative, and two lists: participants and sources.
Every list has its own pages. A source without an existing document stays in the list with `doc_id: null`.

```powershell
venv\Scripts\python.exe run.py k2 --event event:00000000000000008345
```

```powershell
$detail = venv\Scripts\python.exe run.py k2 --event event:00000000000000008345 | Out-String | ConvertFrom-Json
venv\Scripts\python.exe run.py k2 --event event:00000000000000008345 --participants-cursor $detail.participants.next_cursor
```

Both lists are arrays inside the event. MongoDB cuts them, the client gets at most 21 items of each:
`$filter` takes the items after the cursor and `$slice` takes the first 21 of them.

## F1: transactions

Sorted by the own date of the transaction, the newest first, without a date last. Filters: dataset, period,
currency, category, document. A missing amount is `null`, zero is `"0.00"`.

```powershell
venv\Scripts\python.exe run.py f1 --doc doc:00000000000001519411
```

```powershell
venv\Scripts\python.exe run.py f1 --currency USD --category telecom --from 2005-01-01 --to 2006-01-01
```

```js
db.transactions.find({doc_id: "doc:…"}).sort({date: -1, _id: 1}).limit(21)
```

## F2: monthly summary

The same filters as F1 without the document. The transactions are grouped by dataset, month, currency and category.
Every group has the number of transactions, the number of known and missing amounts, and the exact sum of the known
ones. If no amount is known, the sum is `null`. All groups are returned at once (at most 2 239).
It is computed when it is called, nothing is stored.

```powershell
venv\Scripts\python.exe run.py f2 --from 2010-01-01 --to 2011-01-01
```

```js
db.transactions.aggregate([
  {$match: {date: {$gte: from, $lt: to}}},
  {$group: {_id: {dataset: "$dataset", month: "$month", currency: "$currency", category: "$category"},
            count: {$sum: 1},
            known: {$sum: {$cond: [{$eq: ["$amount", null]}, 0, 1]}},
            sum: {$sum: "$amount"}}}
])
```

## Phone record by its ID

A simple check of the 14th layer: the whole record with its own date and the link to the document.

```powershell
venv\Scripts\python.exe run.py call --record comm:00000000000000000001
```

## Which SQL checks which operation

| Operation | SQL file | Operation | SQL file |
|---|---|---|---|
| D1 | `sql/d1.sql` | V3 | `sql/v3.sql`, `sql/v3_groups.sql` |
| D2 | `sql/d2_card.sql`, `sql/v1.sql`, `sql/d2_events.sql` | K1 | `sql/k1_range.sql`, `sql/k1_other.sql` |
| D3 | `sql/d3.sql` | K2 | `sql/k2_event.sql`, `sql/k2_participants.sql`, `sql/k2_sources.sql` |
| V1 | `sql/v1.sql` | F1 | `sql/f1.sql` |
| V2 | `sql/v2.sql`, `sql/v2_value.sql` | F2 | `sql/f2.sql` |
