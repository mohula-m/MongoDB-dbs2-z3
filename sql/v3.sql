-- V3: exact number of documents and mentions of one value.
SELECT v.value_id, v.type, v.text, count(DISTINCT m.document_id) AS doc_count, count(*) AS mention_count
FROM z3.value v
JOIN z3.mention_value m ON m.value_id = v.value_id
WHERE v.value_id = %(value_id)s
GROUP BY v.value_id, v.type, v.text
