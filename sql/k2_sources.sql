-- K2: sources of one event, also the ones without a document.
SELECT z3.make_id('evs', s.id) AS id, s.file_key, s.document_ref_status AS doc_status,
       z3.make_id('doc', s.document_id) AS doc_id
FROM z1.event_source s
WHERE s.event_id = z3.id_number(%(event_id)s)
ORDER BY s.id
