-- V1: values of one document, the most mentioned first. With LIMIT 11 it is also the preview in D2.
SELECT m.value_id, v.type, v.text, count(*) AS mentions
FROM z3.mention_value m
JOIN z3.value v ON v.value_id = m.value_id
WHERE m.document_id = z3.id_number(%(doc_id)s)
  AND (%(value_type)s::text IS NULL OR v.type = %(value_type)s)
GROUP BY m.value_id, v.type, v.text
ORDER BY mentions DESC, m.value_id COLLATE "C"
LIMIT %(limit)s
