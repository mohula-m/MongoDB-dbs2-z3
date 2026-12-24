-- D2: card of one document, original date and the first 500 characters of the text.
SELECT c.doc_id, c.file_key, c.dataset, c.doc_type_raw, c.doc_type, c.day::text AS date, c.date_status,
       c.date_raw, left(d.full_text, 500) AS preview, length(d.full_text) > 500 AS has_more_text
FROM z3.document_card c
JOIN z1.document d ON d.id = c.id
WHERE c.id = z3.id_number(%(doc_id)s)
