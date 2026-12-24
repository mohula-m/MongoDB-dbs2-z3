-- V3: number of documents for every dataset and year. The unknown year (NULL) is last.
SELECT c.dataset, extract(year FROM c.day)::int AS year, count(*) AS docs
FROM (SELECT DISTINCT document_id FROM z3.mention_value WHERE value_id = %(value_id)s) h
JOIN z3.document_card c ON c.id = h.document_id
GROUP BY c.dataset, year
ORDER BY c.dataset COLLATE "C", year NULLS LAST
