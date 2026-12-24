-- K1, modes undated and invalid_interval.
SELECT event_id, headline, type, start_day::text AS start, end_day::text AS "end", end_raw::text AS end_raw,
       interval_state, location
FROM z3.event_card
WHERE interval_state = %(mode)s
  AND (%(event_type)s::text IS NULL OR type = %(event_type)s)
ORDER BY id
