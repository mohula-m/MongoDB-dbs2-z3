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
