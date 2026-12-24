"""Step 4: chooses the test IDs from the data and saves them into results/test_ids.json.

No ID is written by hand. Every ID is the first one (the smallest) with the wanted property,
so the script always chooses the same IDs. It runs before the benchmark.

Run:  python step4_choose_test_ids.py
"""
import json
from pathlib import Path

from app.common import connect_postgres

# Two temporary tables: one row for every document and one row for every value, with their counts.
TABLES = """
CREATE TEMP TABLE docs AS
SELECT c.doc_id AS id, c.id AS number, c.dataset, c.doc_type, c.day, c.date_status,
       coalesce(v.value_count, 0) AS value_count, coalesce(v.mentions, 0) AS mentions,
       coalesce(h.chunks, 0) AS chunks, coalesce(e.events, 0) AS events
FROM z3.document_card c
LEFT JOIN (SELECT document_id, count(DISTINCT value_id) AS value_count, count(*) AS mentions
           FROM z3.mention_value GROUP BY document_id) v ON v.document_id = c.id
LEFT JOIN (SELECT document_id, count(*) AS chunks FROM z1.chunk GROUP BY document_id) h ON h.document_id = c.id
LEFT JOIN (SELECT document_id, count(DISTINCT event_id) AS events
           FROM z1.event_source GROUP BY document_id) e ON e.document_id = c.id;

CREATE TEMP TABLE vals AS
SELECT pairs.value_id AS id, count(*) AS docs, count(docs.day) AS dated_docs
FROM (SELECT DISTINCT value_id, document_id FROM z3.mention_value) pairs
JOIN docs ON docs.number = pairs.document_id
GROUP BY pairs.value_id;
"""

# name of the ID -> query that finds it
QUERIES = {
    # documents by the number of values (D2, V1)
    "doc_most_values": "SELECT id FROM docs ORDER BY value_count DESC, id LIMIT 1",
    "doc_no_values": "SELECT id FROM docs WHERE value_count = 0 ORDER BY id LIMIT 1",
    "doc_10_values": "SELECT id FROM docs WHERE value_count = 10 ORDER BY id LIMIT 1",
    "doc_11_values": "SELECT id FROM docs WHERE value_count = 11 ORDER BY id LIMIT 1",
    # every value has only one mention, so only the value ID decides the order
    "doc_equal_mentions": "SELECT id FROM docs WHERE value_count > 25 AND value_count = mentions ORDER BY id LIMIT 1",
    # a common document has the median number of values
    "doc_common": """SELECT id FROM docs WHERE value_count = (SELECT percentile_disc(0.5) WITHIN GROUP (ORDER BY value_count)
                     FROM docs WHERE value_count > 0) ORDER BY id LIMIT 1""",

    # documents by chunks (D3), events (D2) and transactions (F1)
    "doc_most_chunks": "SELECT id FROM docs ORDER BY chunks DESC, id LIMIT 1",
    "doc_no_chunks": "SELECT id FROM docs WHERE chunks = 0 ORDER BY id LIMIT 1",
    "doc_11_chunks": "SELECT id FROM docs WHERE chunks = 11 ORDER BY id LIMIT 1",
    "doc_most_events": "SELECT id FROM docs ORDER BY events DESC, id LIMIT 1",
    "doc_most_transactions": """SELECT doc_id FROM z3.transaction_card WHERE doc_id IS NOT NULL
                                GROUP BY doc_id ORDER BY count(*) DESC, doc_id LIMIT 1""",

    # documents by the text and by the date (D2)
    "doc_longest_text": "SELECT z3.make_id('doc', id) FROM z1.document ORDER BY octet_length(full_text) DESC, id LIMIT 1",
    "doc_empty_text": "SELECT z3.make_id('doc', id) FROM z1.document WHERE full_text = '' ORDER BY id LIMIT 1",
    "doc_500_characters": "SELECT z3.make_id('doc', id) FROM z1.document WHERE length(full_text) = 500 ORDER BY id LIMIT 1",
    "doc_date_missing": "SELECT id FROM docs WHERE date_status = 'missing' ORDER BY id LIMIT 1",
    "doc_date_imprecise": "SELECT id FROM docs WHERE date_status = 'imprecise' ORDER BY id LIMIT 1",
    "doc_date_unparseable": "SELECT id FROM docs WHERE date_status = 'unparseable' ORDER BY id LIMIT 1",
    "doc_date_out_of_window": "SELECT id FROM docs WHERE date_status = 'out_of_window' ORDER BY id LIMIT 1",
    "unknown_doc": "SELECT z3.make_id('doc', max(id) + 1) FROM z1.document",

    # a day with three pages of documents (D1)
    "d1_day": """SELECT day::text FROM docs WHERE day IS NOT NULL
                 GROUP BY day HAVING count(*) BETWEEN 41 AND 59 ORDER BY day LIMIT 1""",

    # values by the number of documents (V2, V3)
    "value_most_docs": "SELECT id FROM vals ORDER BY docs DESC, id LIMIT 1",
    "value_1_doc": "SELECT id FROM vals WHERE docs = 1 ORDER BY id LIMIT 1",
    "value_50_docs": "SELECT id FROM vals WHERE docs = 50 ORDER BY id LIMIT 1",
    # a common value = the median of the values that have more than one page
    "value_common": """SELECT id FROM vals WHERE docs = (SELECT percentile_disc(0.5) WITHIN GROUP (ORDER BY docs)
                       FROM vals WHERE docs > 20) ORDER BY id LIMIT 1""",

    # a frequent value, but most of its documents have no date
    "value_undated": "SELECT id FROM vals WHERE docs > 5000 ORDER BY dated_docs::float / docs, id LIMIT 1",

    # events (K1, K2)
    "event_most_participants": """SELECT z3.make_id('event', event_id) FROM z1.event_participant
                                  GROUP BY event_id ORDER BY count(*) DESC, event_id LIMIT 1""",
    "event_most_sources": """SELECT z3.make_id('event', event_id) FROM z1.event_source
                             GROUP BY event_id ORDER BY count(*) DESC, event_id LIMIT 1""",
    "event_unresolved_source": """SELECT z3.make_id('event', event_id) FROM z1.event_source
                                  WHERE document_id IS NULL ORDER BY event_id LIMIT 1""",
    "unknown_event": "SELECT z3.make_id('event', max(id) + 1) FROM z1.event",
    "event_type": "SELECT type FROM z3.event_card GROUP BY type ORDER BY count(*) DESC, type LIMIT 1",
    "one_day_event": """SELECT start_day::text FROM z3.event_card
                        WHERE interval_state = 'valid' AND end_day IS NULL ORDER BY id LIMIT 1""",
    "long_event_start": """SELECT start_day::text FROM z3.event_card
                           WHERE interval_state = 'valid' ORDER BY end_day - start_day DESC NULLS LAST, id LIMIT 1""",
    "long_event_end": """SELECT end_day::text FROM z3.event_card
                         WHERE interval_state = 'valid' ORDER BY end_day - start_day DESC NULLS LAST, id LIMIT 1""",
    "busy_month": """SELECT date_trunc('month', start_day)::date::text AS month FROM z3.event_card
                     WHERE start_day IS NOT NULL GROUP BY month ORDER BY count(*) DESC, month LIMIT 1""",

    # transactions (F1, F2)
    "txn_dataset": "SELECT dataset FROM z3.transaction_card GROUP BY dataset ORDER BY count(*) DESC, dataset LIMIT 1",
    "txn_category": """SELECT category FROM z3.transaction_card WHERE category IS NOT NULL
                       GROUP BY category HAVING count(*) < 2000 ORDER BY count(*) DESC, category LIMIT 1""",
}


def main():
    test_ids = {}
    with connect_postgres() as pg:
        pg.execute(TABLES)
        for name, sql in QUERIES.items():
            row = pg.execute(sql).fetchone()
            test_ids[name] = list(row.values())[0] if row else None        # None: our data have no such case
        # a dataset and a type that have many documents with a date and also without it (D1)
        row = pg.execute("""SELECT dataset, doc_type FROM docs WHERE doc_type IS NOT NULL
                            GROUP BY dataset, doc_type
                            HAVING count(*) BETWEEN 1000 AND 5000 AND count(*) - count(day) > 100
                            ORDER BY count(*), dataset, doc_type LIMIT 1""").fetchone()
        test_ids["d1_dataset"] = row["dataset"]
        test_ids["d1_doc_type"] = row["doc_type"]

    Path("results").mkdir(exist_ok=True)
    Path("results/test_ids.json").write_text(json.dumps(test_ids, indent=2), encoding="utf-8")
    print(json.dumps(test_ids, indent=2))


if __name__ == "__main__":
    main()
