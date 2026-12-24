-- one row = one value
CREATE TABLE z3.value AS
SELECT DISTINCT value_id, type, text FROM z3.value_map;

ALTER TABLE z3.value ADD PRIMARY KEY (value_id);

-- one row = one mention that has a value and an existing document
CREATE TABLE z3.mention_value AS
SELECT m.id AS mention_id, m.document_id, v.value_id
FROM z1.entity_mention m
JOIN z3.value_map v ON v.entity_type = m.entity_type AND v.original = m.value
WHERE m.document_id IS NOT NULL;

-- indexes for both directions: values of a document (D2, V1) and documents of a value (V2, V3)
CREATE INDEX mention_value_document ON z3.mention_value (document_id, value_id);
CREATE INDEX mention_value_value ON z3.mention_value (value_id, document_id);

-- index in the order of D1 and V2: the usable day of the document, newest first, without a date last
CREATE INDEX IF NOT EXISTS document_day ON z1.document (
    (CASE WHEN date_precision = 'day' AND date_from = date_to
           AND date_from BETWEEN '1900-01-01' AND '2026-12-31' THEN date_from END) DESC NULLS LAST, id);

-- indexes on links between the tables of Z1
CREATE INDEX IF NOT EXISTS event_source_document ON z1.event_source (document_id, event_id);
CREATE INDEX IF NOT EXISTS event_source_event_id ON z1.event_source (event_id, id);
CREATE INDEX IF NOT EXISTS event_participant_event_id ON z1.event_participant (event_id, id);
CREATE INDEX IF NOT EXISTS transaction_document ON z1.financial_transaction (document_id);

-- Views: only saved SELECTs, they store no data. They contain the date rules from chapter 4,
-- written in SQL again (not taken from the Python code), so the check is independent.

CREATE VIEW z3.document_card AS
SELECT d.id,
       z3.make_id('doc', d.id) AS doc_id,
       d.file_key,
       d.dataset,
       d.document_type AS doc_type_raw,
       t.doc_type,
       d.date_raw,
       CASE WHEN d.date_precision = 'day' AND d.date_from = d.date_to
             AND d.date_from BETWEEN '1900-01-01' AND '2026-12-31' THEN d.date_from END AS day,
       CASE WHEN d.date_status = 'missing' THEN 'missing'
            WHEN d.date_status = 'unparsed' THEN 'unparseable'
            WHEN d.date_precision <> 'day' OR d.date_from <> d.date_to THEN 'imprecise'
            WHEN d.date_from NOT BETWEEN '1900-01-01' AND '2026-12-31' THEN 'out_of_window'
            ELSE 'usable' END AS date_status
FROM z1.document d
LEFT JOIN z3.doc_type_map t ON t.original = d.document_type;

CREATE VIEW z3.event_card AS
SELECT e.id,
       z3.make_id('event', e.id) AS event_id,
       e.headline,
       e.event_type AS type,
       e.location,
       e.narrative,
       e.event_date AS start_raw,
       e.event_end_date AS end_raw,
       CASE WHEN e.event_date BETWEEN '1900-01-01' AND '2026-12-31' THEN e.event_date END AS start_day,
       CASE WHEN e.event_end_date BETWEEN '1900-01-01' AND '2026-12-31' THEN e.event_end_date END AS end_day,
       CASE WHEN e.event_date IS NULL OR e.event_date NOT BETWEEN '1900-01-01' AND '2026-12-31' THEN 'undated'
            WHEN e.event_end_date < e.event_date OR e.event_end_date > '2026-12-31' THEN 'invalid_interval'
            ELSE 'valid' END AS interval_state
FROM z1.event e;

CREATE VIEW z3.transaction_card AS
SELECT t.id,
       z3.make_id('txn', t.id) AS txn_id,
       t.dataset,
       CASE WHEN t.transaction_date BETWEEN '1900-01-01' AND '2026-12-31' THEN t.transaction_date END AS day,
       CASE WHEN t.transaction_date IS NULL THEN 'missing'
            WHEN t.transaction_date BETWEEN '1900-01-01' AND '2026-12-31' THEN 'usable'
            ELSE 'out_of_window' END AS date_status,
       t.amount,
       t.currency,
       t.merchant_name AS merchant,
       t.merchant_category AS category,
       t.file_key,
       t.document_id,
       z3.make_id('doc', t.document_id) AS doc_id,
       t.document_ref_status AS doc_status
FROM z1.financial_transaction t;

-- current statistics for the query planner
ANALYZE;
