-- V2: documents of one value. The same order and the same card as in D1.
SELECT c.doc_id, c.file_key, c.dataset, c.doc_type_raw, c.doc_type, c.day::text AS date, c.date_status, h.mentions
FROM (SELECT document_id, count(*) AS mentions
      FROM z3.mention_value
      WHERE value_id = %(value_id)s
      GROUP BY document_id) h
JOIN z3.document_card c ON c.id = h.document_id
WHERE (%(dataset)s::text IS NULL OR c.dataset = %(dataset)s)
  AND (%(date_from)s::date IS NULL OR (c.day >= %(date_from)s AND c.day < %(date_to)s))
  AND (NOT %(undated_only)s OR c.day IS NULL)
ORDER BY c.day DESC NULLS LAST, c.id
LIMIT %(limit)s OFFSET %(skip)s
