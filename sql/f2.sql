-- F2: monthly summary. In every column the missing value (NULL) is last.
SELECT dataset, to_char(day, 'YYYY-MM') AS month, currency, category,
       count(*) AS count,
       count(amount) AS known_amounts,
       count(*) - count(amount) AS missing_amounts,
       round(sum(amount), 2)::text AS sum
FROM z3.transaction_card
WHERE (%(dataset)s::text IS NULL OR dataset = %(dataset)s)
  AND (%(date_from)s::date IS NULL OR (day >= %(date_from)s AND day < %(date_to)s))
  AND (NOT %(undated_only)s OR day IS NULL)
  AND (%(currency)s::text IS NULL OR currency = %(currency)s)
  AND (%(category)s::text IS NULL OR category = %(category)s)
GROUP BY dataset, month, currency, category
ORDER BY dataset COLLATE "C", month, currency COLLATE "C", category COLLATE "C"
