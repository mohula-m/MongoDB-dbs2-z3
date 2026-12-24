-- How big can things get? The design of the collections depends on these numbers.
-- Run: docker exec -i dbs2-postgres psql -U postgres -d dbs2_p1 < sql/cardinalities.sql
SELECT 'bytes in the text of one document' AS what, max(octet_length(full_text)) AS maximum FROM z1.document
UNION ALL
SELECT 'bytes in one chunk', max(octet_length(content)) FROM z1.chunk
UNION ALL
SELECT 'chunks of one document', max(n) FROM (SELECT count(*) AS n FROM z1.chunk GROUP BY document_id) t
UNION ALL
SELECT 'mentions in one document', max(n)
FROM (SELECT count(*) AS n FROM z1.entity_mention WHERE document_id IS NOT NULL GROUP BY document_id) t
UNION ALL
SELECT 'different values in one document', max(n)
FROM (SELECT count(DISTINCT value_id) AS n FROM z3.mention_value GROUP BY document_id) t
UNION ALL
SELECT 'documents of one value', max(n)
FROM (SELECT count(DISTINCT document_id) AS n FROM z3.mention_value GROUP BY value_id) t
UNION ALL
SELECT 'participants of one event', max(n) FROM (SELECT count(*) AS n FROM z1.event_participant GROUP BY event_id) t
UNION ALL
SELECT 'sources of one event', max(n) FROM (SELECT count(*) AS n FROM z1.event_source GROUP BY event_id) t
UNION ALL
SELECT 'events of one document', max(n)
FROM (SELECT count(DISTINCT event_id) AS n FROM z1.event_source WHERE document_id IS NOT NULL GROUP BY document_id) t
UNION ALL
SELECT 'transactions of one document', max(n)
FROM (SELECT count(*) AS n FROM z1.financial_transaction WHERE document_id IS NOT NULL GROUP BY document_id) t;
