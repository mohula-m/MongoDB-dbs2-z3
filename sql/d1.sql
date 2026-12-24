-- D1: list of documents. The newest are first, documents without a usable date are last.
SELECT doc_id, file_key, dataset, doc_type_raw, doc_type, day::text AS date, date_status
FROM z3.document_card
WHERE (%(dataset)s::text IS NULL OR dataset = %(dataset)s)
  AND (%(doc_type)s::text IS NULL OR doc_type = %(doc_type)s)
  AND (%(date_from)s::date IS NULL OR (day >= %(date_from)s AND day < %(date_to)s))
  AND (NOT %(undated_only)s OR day IS NULL)
ORDER BY day DESC NULLS LAST, id
LIMIT %(limit)s
