-- Cardinalities and sizes for the design checkpoint (docs/checkpoint.md, section 2).
-- Run: docker exec -i dbs2-postgres psql -U postgres -d dbs2_p1 < checks/sql/cardinalities.sql
--
-- A "value" here is (entity_type, Z1 value_norm). Z1 value_norm = lower + trim + one space.
-- Z3 adds NFKC + casefold, which can only merge a few more texts, so these numbers are
-- a close upper estimate of the number of values and a close lower estimate of history length.
\pset footer off
\timing on

-- One row per (value, document) for the 5 supported types = the future value-document link.
CREATE TEMP TABLE vd AS
SELECT entity_type, value_norm, document_id, count(*) AS mentions
FROM z1.entity_mention
WHERE entity_type IN ('person', 'organization', 'location', 'email_address', 'phone_number')
  AND document_id IS NOT NULL AND value_norm <> ''
GROUP BY 1, 2, 3;
ANALYZE vd;

\echo '== A. distribution per object (max / p99 / median / average)'
WITH m(metric, n) AS (
          SELECT 'text bytes per document', octet_length(full_text)::bigint FROM z1.document
UNION ALL SELECT 'distinct values per document', count(*) FROM vd GROUP BY document_id
UNION ALL SELECT 'mentions per document (5 types)', sum(mentions) FROM vd GROUP BY document_id
UNION ALL SELECT 'documents per value (history)', count(*) FROM vd GROUP BY entity_type, value_norm
UNION ALL SELECT 'mentions per value-document pair', mentions FROM vd
UNION ALL SELECT 'chunks per document', count(*) FROM z1.chunk GROUP BY document_id
UNION ALL SELECT 'chunk content bytes', octet_length(content)::bigint FROM z1.chunk
UNION ALL SELECT 'sources per event', count(*) FROM z1.event_source GROUP BY event_id
UNION ALL SELECT 'participants per event', count(*) FROM z1.event_participant GROUP BY event_id
UNION ALL SELECT 'distinct events per document', count(DISTINCT event_id) FROM z1.event_source
          WHERE document_id IS NOT NULL GROUP BY document_id
UNION ALL SELECT 'transactions per document', count(*) FROM z1.financial_transaction
          WHERE document_id IS NOT NULL GROUP BY document_id
)
SELECT metric, count(*) AS objects, max(n) AS max,
       percentile_disc(0.99) WITHIN GROUP (ORDER BY n) AS p99,
       percentile_disc(0.5)  WITHIN GROUP (ORDER BY n) AS median,
       round(avg(n), 1) AS average
FROM m GROUP BY metric ORDER BY metric;

\echo '== B. totals'
SELECT (SELECT count(*) FROM vd)                                          AS value_document_pairs,
       (SELECT count(*) FROM (SELECT DISTINCT entity_type, value_norm FROM vd) v) AS distinct_values,
       (SELECT count(*) FROM (SELECT 1 FROM vd GROUP BY entity_type, value_norm
                              HAVING count(*) > 10000) v)                AS values_over_10000_docs,
       (SELECT count(*) FROM z1.document d
         WHERE NOT EXISTS (SELECT 1 FROM z1.chunk c WHERE c.document_id = d.id)) AS documents_without_chunks,
       (SELECT count(*) FROM z1.document WHERE octet_length(full_text) > 1048576)  AS texts_over_1_mib,
       (SELECT count(*) FROM z1.document WHERE octet_length(full_text) > 16777216) AS texts_over_16_mib;

\echo '== C. ten longest histories (type and size only, no texts)'
SELECT entity_type, count(*) AS documents, sum(mentions) AS mentions
FROM vd GROUP BY entity_type, value_norm ORDER BY documents DESC LIMIT 10;

\echo '== D. V3 groups (dataset, year of usable date) per value'
WITH g AS (
  SELECT vd.entity_type, vd.value_norm, d.dataset,
         CASE WHEN d.date_precision = 'day' AND d.date_from BETWEEN '1900-01-01' AND '2026-12-31'
              THEN extract(year FROM d.date_from) END AS year
  FROM vd JOIN z1.document d ON d.id = vd.document_id
  GROUP BY 1, 2, 3, 4
)
SELECT max(n) AS max_groups, percentile_disc(0.99) WITHIN GROUP (ORDER BY n) AS p99,
       percentile_disc(0.5) WITHIN GROUP (ORDER BY n) AS median
FROM (SELECT count(*) AS n FROM g GROUP BY entity_type, value_norm) s;

\echo '== E. datasets'
SELECT dataset, count(*) AS documents FROM z1.document GROUP BY 1 ORDER BY 2 DESC;
