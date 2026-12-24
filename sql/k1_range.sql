-- K1, mode range: valid events that touch the period [date_from, date_to).
SELECT event_id, headline, type, start_day::text AS start, end_day::text AS "end", end_raw::text AS end_raw,
       interval_state, location
FROM z3.event_card
WHERE interval_state = 'valid'
  AND start_day < %(date_to)s::date
  AND coalesce(end_day, start_day) + 1 > %(date_from)s::date
  AND (%(event_type)s::text IS NULL OR type = %(event_type)s)
ORDER BY start_day, id
