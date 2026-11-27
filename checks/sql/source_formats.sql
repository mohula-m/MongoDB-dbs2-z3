-- Real formats in Z1 that the Z3 rules (section 4) must handle. Run: psql -d dbs2_p1 -f checks/sql/source_formats.sql
\pset footer off
\echo '== 1. entity types as written in the source (top 15)'
SELECT entity_type, count(*) FROM z1.entity_mention GROUP BY 1 ORDER BY 2 DESC LIMIT 15;
\echo '== 2. mention texts (1% sample): how many change by simple trim/space/lower'
SELECT count(*) AS sample,
       count(*) FILTER (WHERE value <> btrim(value)) AS spaces_at_ends,
       count(*) FILTER (WHERE value ~ '\s\s|[\t\n\r]') AS double_space_tab_newline,
       count(*) FILTER (WHERE value <> lower(value)) AS has_upper_case,
       count(*) FILTER (WHERE btrim(value) = '') AS empty_after_trim
FROM z1.entity_mention TABLESAMPLE SYSTEM (1);
\echo '== 3. document types: distinct raw vs after lower+trim+space'
SELECT count(DISTINCT document_type) AS raw_variants,
       count(DISTINCT lower(regexp_replace(btrim(document_type), '\s+', ' ', 'g'))) AS after_normalizing,
       count(*) FILTER (WHERE document_type IS NULL) AS no_type
FROM z1.document;
\echo '== 4. document dates by Z1 status / precision'
SELECT date_status, date_precision, count(*),
       count(*) FILTER (WHERE date_precision='day' AND date_from > '2026-12-31') AS after_2026
FROM z1.document GROUP BY 1,2 ORDER BY 3 DESC;
\echo '== 5. transactions: money and dates'
SELECT count(*) AS all_tx,
       count(*) FILTER (WHERE amount IS NULL) AS amount_missing,
       count(*) FILTER (WHERE amount = 0) AS amount_zero,
       count(*) FILTER (WHERE amount < 0) AS amount_negative,
       count(*) FILTER (WHERE scale(amount) > 2) AS more_than_2_decimals,
       count(DISTINCT currency) AS currencies,
       count(*) FILTER (WHERE transaction_date IS NULL) AS date_missing,
       count(*) FILTER (WHERE document_ref_status='not_found') AS doc_not_found
FROM z1.financial_transaction;
\echo '== 6. largest source IDs vs exact JS Number limit 9007199254740991'
SELECT 'document' t, max(id) FROM z1.document UNION ALL SELECT 'chunk', max(id) FROM z1.chunk
UNION ALL SELECT 'entity_mention', max(id) FROM z1.entity_mention UNION ALL SELECT 'event', max(id) FROM z1.event
UNION ALL SELECT 'transaction', max(id) FROM z1.financial_transaction;
\echo '== 7. the same number used as ID in several layers'
SELECT count(*) AS doc_ids_also_event_ids FROM z1.document d JOIN z1.event e USING (id);
