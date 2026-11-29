-- Preparation of the PostgreSQL side for the SQL checks and the benchmark.
-- Run after python -m z3.build (which writes z3ref.value_map / doc_type_map with the shared Python
-- normalization, because PostgreSQL has no Unicode casefold):
--   docker exec -i dbs2-postgres psql -U postgres -d dbs2_p1 < checks/sql/prepare_pg.sql
--
-- Allowed by section 8: additional indexes and shared helper data for identity and normalization.
-- The relational storage of Z1 stays the basis: no ready cards, answers or summaries are stored here.
-- z3ref.mention_value is one row per resolved source mention (the normalization result of that
-- mention), NOT the aggregated value-document pairs of the MongoDB model.

\timing on
SET max_parallel_workers_per_gather = 0;   -- the Docker default /dev/shm (64 MB) is too small for them

DROP TABLE IF EXISTS z3ref.value, z3ref.mention_value;

-- identity of a value: value_id -> (type, normalized text)
CREATE TABLE z3ref.value AS
SELECT DISTINCT value_id, value_type, value_norm FROM z3ref.value_map;
ALTER TABLE z3ref.value ADD PRIMARY KEY (value_id);

-- normalization result of every mention with a resolved document and a value
CREATE TABLE z3ref.mention_value AS
SELECT m.id AS mention_id, m.document_id, vm.value_id
FROM z1.entity_mention m
JOIN z3ref.value_map vm ON vm.entity_type = m.entity_type AND vm.value = m.value
WHERE m.document_id IS NOT NULL;
ALTER TABLE z3ref.mention_value ADD PRIMARY KEY (mention_id);
CREATE INDEX mention_value_value_doc ON z3ref.mention_value (value_id, document_id);   -- V2, V3
CREATE INDEX mention_value_doc_value ON z3ref.mention_value (document_id, value_id);   -- D2, V1
-- (no COLLATE "C" on these two: the filters compare value_id with the default collation, and an index
--  with another collation is not used for them; equality is the same, the order is set in each query)

-- indexes on Z1 for the reference operations (Z1 itself had only primary and unique keys)
CREATE INDEX IF NOT EXISTS event_source_document ON z1.event_source (document_id, event_id);       -- D2 events
CREATE INDEX IF NOT EXISTS event_participant_event_id ON z1.event_participant (event_id, id);      -- K2
CREATE INDEX IF NOT EXISTS event_source_event_id ON z1.event_source (event_id, id);                -- K2
CREATE INDEX IF NOT EXISTS transaction_document ON z1.financial_transaction (document_id);         -- F1 from D2
CREATE INDEX IF NOT EXISTS document_dataset ON z1.document (dataset);                              -- D1 filter

ANALYZE z3ref.value;
ANALYZE z3ref.mention_value;
ANALYZE z3ref.doc_type_map;
ANALYZE z1.document;
ANALYZE z1.chunk;
ANALYZE z1.entity_mention;
ANALYZE z1.event;
ANALYZE z1.event_participant;
ANALYZE z1.event_source;
ANALYZE z1.financial_transaction;

SELECT (SELECT count(*) FROM z3ref.value) AS values, (SELECT count(*) FROM z3ref.mention_value) AS mention_values;
