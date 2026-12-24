-- K2: one event with the original dates and the narrative.
SELECT event_id, headline, type, start_day::text AS start, end_day::text AS "end", end_raw::text AS end_raw,
       interval_state, location, start_raw::text AS start_raw, narrative
FROM z3.event_card
WHERE id = z3.id_number(%(event_id)s)
