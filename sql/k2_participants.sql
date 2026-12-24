-- K2: participants of one event.
SELECT z3.make_id('evp', p.id) AS id, p.person_name AS name, p.role
FROM z1.event_participant p
WHERE p.event_id = z3.id_number(%(event_id)s)
ORDER BY p.id
