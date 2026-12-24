-- F1: list of transactions. The newest are first, transactions without a usable date are last.
SELECT txn_id, dataset, day::text AS date, date_status, round(amount, 2)::text AS amount, currency, merchant, category,
       file_key, doc_id, doc_status
FROM z3.transaction_card
WHERE (%(dataset)s::text IS NULL OR dataset = %(dataset)s)
  AND (%(date_from)s::date IS NULL OR (day >= %(date_from)s AND day < %(date_to)s))
  AND (NOT %(undated_only)s OR day IS NULL)
  AND (%(currency)s::text IS NULL OR currency = %(currency)s)
  AND (%(category)s::text IS NULL OR category = %(category)s)
  AND (%(doc_id)s::text IS NULL OR document_id = z3.id_number(%(doc_id)s))
ORDER BY day DESC NULLS LAST, id
