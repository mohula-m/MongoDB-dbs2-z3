-- D2 for the benchmark: the most mentioned values of a document (11 rows = 10 + one more).
-- First we find the 11 values, then we read their texts. (v1.sql reads all texts, it is slower.)
SELECT top.value_id, v.type, v.text, top.mentions
FROM (SELECT value_id, count(*) AS mentions
      FROM z3.mention_value
      WHERE document_id = z3.id_number(%(doc_id)s)
      GROUP BY value_id
      ORDER BY mentions DESC, value_id COLLATE "C"
      LIMIT 11) top
JOIN z3.value v ON v.value_id = top.value_id
ORDER BY top.mentions DESC, top.value_id COLLATE "C"
