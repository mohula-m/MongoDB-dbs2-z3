-- V2 for the benchmark: one page (21 rows) after the document (last_date, last_id).
-- The documents with a date and without a date are two separate parts. PostgreSQL can then start
-- directly at the right place of the index document_day and stop after 21 documents.
-- One condition with OR would be shorter, but the index would be read from the beginning.
WITH dated AS (
    SELECT c.id, c.day FROM z3.document_card c
    WHERE c.day <= %(last_date)s::date AND (c.day < %(last_date)s::date OR c.id > z3.id_number(%(last_id)s))
      AND EXISTS (SELECT 1 FROM z3.mention_value m WHERE m.document_id = c.id AND m.value_id = %(value_id)s)
    ORDER BY c.day DESC NULLS LAST, c.id
    LIMIT 21
), undated AS (
    SELECT c.id, c.day FROM z3.document_card c
    WHERE c.day IS NULL AND (%(last_date)s::date IS NOT NULL OR c.id > z3.id_number(%(last_id)s))
      AND EXISTS (SELECT 1 FROM z3.mention_value m WHERE m.document_id = c.id AND m.value_id = %(value_id)s)
    ORDER BY c.day DESC NULLS LAST, c.id
    LIMIT 21
), page AS (
    SELECT * FROM dated UNION ALL SELECT * FROM undated
    ORDER BY day DESC NULLS LAST, id
    LIMIT 21
)
SELECT c.doc_id, c.file_key, c.dataset, c.doc_type_raw, c.doc_type, c.day::text AS date, c.date_status,
       (SELECT count(*) FROM z3.mention_value m WHERE m.document_id = c.id AND m.value_id = %(value_id)s) AS mentions
FROM page
JOIN z3.document_card c ON c.id = page.id
ORDER BY c.day DESC NULLS LAST, c.id
