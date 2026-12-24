-- D2: events that have the document among their sources. Every event is there only once.
SELECT z3.make_id('event', e.id) AS event_id, e.headline
FROM z1.event e
WHERE e.id IN (SELECT event_id FROM z1.event_source WHERE document_id = z3.id_number(%(doc_id)s))
ORDER BY e.id
LIMIT %(limit)s
