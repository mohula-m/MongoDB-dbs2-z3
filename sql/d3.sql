-- D3: chunks of one document. Chunks without an index are last.
SELECT z3.make_id('chunk', id) AS chunk_id, z3.make_id('doc', document_id) AS doc_id,
       chunk_index, content, char_start, char_end, token_count
FROM z1.chunk
WHERE document_id = z3.id_number(%(doc_id)s)
ORDER BY chunk_index NULLS LAST, id
