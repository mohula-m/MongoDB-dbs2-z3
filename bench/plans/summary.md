# Execution plans (outside the timing)

One line per DB command of the answer. MongoDB: winning plan, index keys and documents examined. PostgreSQL: plan nodes from the top, rows produced by the scan nodes. The full plans are in the files next to this one.

## D2 typical document (3 values (median of documents with values))

MongoDB, 3 commands:

- `find` build_meta: EXPRESS_IXSCAN _id_; keys examined 1, documents examined 1, returned 1, 0 ms
- `find` documents: EXPRESS_IXSCAN _id_; keys examined 1, documents examined 1, returned 1, 0 ms
- `find` events: LIMIT > PROJECTION_SIMPLE > FETCH > IXSCAN d2_events; keys examined 0, documents examined 0, returned 0, 0 ms

PostgreSQL, 4 statements:

- Nested Loop Left Join > Index Scan using document_pkey on document d > Index Scan using doc_type_map_pkey on doc_type_map t; rows from scans 2, 0.118 ms
- Index Only Scan using document_pkey on document; rows from scans 1, 0.015 ms
- Limit > Sort > Subquery Scan on g > GroupAggregate > Incremental Sort > Nested Loop > …; rows from scans 9, 0.133 ms
- Limit > Sort > Nested Loop > HashAggregate > Index Only Scan using event_source_document on event_source s > Index Scan using event_pkey on event e; rows from scans 0, 0.030 ms

## D2 most values (4200 values)

MongoDB, 3 commands:

- `find` build_meta: EXPRESS_IXSCAN _id_; keys examined 1, documents examined 1, returned 1, 0 ms
- `find` documents: EXPRESS_IXSCAN _id_; keys examined 1, documents examined 1, returned 1, 0 ms
- `find` events: LIMIT > PROJECTION_SIMPLE > FETCH > IXSCAN d2_events; keys examined 0, documents examined 0, returned 0, 0 ms

PostgreSQL, 4 statements:

- Nested Loop Left Join > Index Scan using document_pkey on document d > Index Scan using doc_type_map_pkey on doc_type_map t; rows from scans 2, 1.542 ms
- Index Only Scan using document_pkey on document; rows from scans 1, 0.038 ms
- Limit > Sort > Subquery Scan on g > HashAggregate > Hash Join > Index Only Scan using mention_value_doc_value on mention_value mv > …; rows from scans 336949, 138.367 ms
- Limit > Sort > Nested Loop > HashAggregate > Index Only Scan using event_source_document on event_source s > Index Scan using event_pkey on event e; rows from scans 0, 0.055 ms

## D2 most events (352 events)

MongoDB, 3 commands:

- `find` build_meta: EXPRESS_IXSCAN _id_; keys examined 1, documents examined 1, returned 1, 0 ms
- `find` documents: EXPRESS_IXSCAN _id_; keys examined 1, documents examined 1, returned 1, 0 ms
- `find` events: LIMIT > PROJECTION_SIMPLE > FETCH > IXSCAN d2_events; keys examined 21, documents examined 21, returned 21, 0 ms

PostgreSQL, 4 statements:

- Nested Loop Left Join > Index Scan using document_pkey on document d > Index Scan using doc_type_map_pkey on doc_type_map t; rows from scans 1, 0.121 ms
- Index Only Scan using document_pkey on document; rows from scans 1, 0.027 ms
- Limit > Sort > Subquery Scan on g > GroupAggregate > Incremental Sort > Nested Loop > …; rows from scans 0, 0.041 ms
- Limit > Merge Semi Join > Index Scan using event_pkey on event e > Index Only Scan using event_source_document on event_source s; rows from scans 704, 0.218 ms

## V2 typical history, first page (46 documents (median of values with > 20))

MongoDB, 3 commands:

- `find` values: EXPRESS_IXSCAN _id_; keys examined 1, documents examined 1, returned 1, 0 ms
- `find` build_meta: EXPRESS_IXSCAN _id_; keys examined 1, documents examined 1, returned 1, 0 ms
- `find` value_docs: LIMIT > PROJECTION_SIMPLE > FETCH > IXSCAN v2; keys examined 21, documents examined 21, returned 21, 1 ms

PostgreSQL, 2 statements:

- Nested Loop Semi Join > Index Scan using value_pkey on value v > Index Only Scan using mention_value_value_doc on mention_value mv; rows from scans 2, 0.066 ms
- Limit > Sort > Nested Loop Left Join > Nested Loop > GroupAggregate > Index Only Scan using mention_value_value_doc on mention_value mv > …; rows from scans 138, 0.501 ms

## V2 most frequent value, first page (311773 documents)

MongoDB, 3 commands:

- `find` values: EXPRESS_IXSCAN _id_; keys examined 1, documents examined 1, returned 1, 0 ms
- `find` build_meta: EXPRESS_IXSCAN _id_; keys examined 1, documents examined 1, returned 1, 0 ms
- `find` value_docs: LIMIT > PROJECTION_SIMPLE > FETCH > IXSCAN v2; keys examined 21, documents examined 21, returned 21, 0 ms

PostgreSQL, 2 statements:

- Nested Loop Semi Join > Index Scan using value_pkey on value v > Index Only Scan using mention_value_value_doc on mention_value mv; rows from scans 2, 0.060 ms
- Limit > Sort > Hash Left Join > Hash Join > Seq Scan on document d > Hash > …; rows from scans 2056794, 1606.411 ms

## V2 most frequent value, after 10 000 (311773 documents)

MongoDB, 3 commands:

- `find` values: EXPRESS_IXSCAN _id_; keys examined 1, documents examined 1, returned 1, 0 ms
- `find` build_meta: EXPRESS_IXSCAN _id_; keys examined 1, documents examined 1, returned 1, 0 ms
- `find` value_docs: LIMIT > PROJECTION_SIMPLE > FETCH > SORT_MERGE > 3 × (FETCH > IXSCAN v2); keys examined 22, documents examined 22, returned 21, 114 ms

PostgreSQL, 2 statements:

- Nested Loop Semi Join > Index Scan using value_pkey on value v > Index Only Scan using mention_value_value_doc on mention_value mv; rows from scans 2, 0.117 ms
- Limit > Sort > Nested Loop Left Join > Hash Join > Seq Scan on document d > Hash > …; rows from scans 1977021, 1589.680 ms

## V2 most frequent value, after 200 000 (311773 documents)

MongoDB, 3 commands:

- `find` values: EXPRESS_IXSCAN _id_; keys examined 1, documents examined 1, returned 1, 0 ms
- `find` build_meta: EXPRESS_IXSCAN _id_; keys examined 1, documents examined 1, returned 1, 0 ms
- `find` value_docs: LIMIT > PROJECTION_SIMPLE > FETCH > SORT_MERGE > 3 × (FETCH > IXSCAN v2); keys examined 23, documents examined 22, returned 21, 21 ms

PostgreSQL, 2 statements:

- Nested Loop Semi Join > Index Scan using value_pkey on value v > Index Only Scan using mention_value_value_doc on mention_value mv; rows from scans 2, 0.069 ms
- Limit > Sort > Nested Loop Left Join > Hash Join > Seq Scan on document d > Hash > …; rows from scans 1452004, 1157.282 ms
