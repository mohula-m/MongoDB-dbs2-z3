"""Reference implementation of the ten operations in SQL over the relational Z1 model.

Independent of the MongoDB model: every answer is computed from the Z1 tables. The only shared data
are the helper tables of schema z3ref (normalized value / document type texts and value IDs, because
PostgreSQL has no Unicode casefold) prepared by checks/sql/prepare_pg.sql. The date statuses, the
window, the interval rules, the order and the money format are written again here in SQL.

Each list function takes `after` = the logical position of the last item of the previous page
(the same boundary a MongoDB cursor holds) and returns {items, has_more, position}.
Logical ids: 'doc:' || lpad(id::text, 20, '0'); the numeric order of ids equals their binary order.
Text order (value ids, datasets, ...) uses COLLATE "C" = byte order, like MongoDB without collation.
"""
import sys
from datetime import date
from pathlib import Path

from psycopg.rows import dict_row

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from z3.dates import parse_period  # noqa: E402  (shared input validation of the period filter)
from z3.ids import parse_source_id  # noqa: E402
from z3.normalize import normalize_text, normalize_value_type  # noqa: E402  (input of the doc type filter)

PAGE, CHUNK_PAGE, PREVIEW_VALUES = 20, 10, 10
NOT_FOUND = {"status": "not_found"}

WINDOW = "'1900-01-01'::date AND '2026-12-31'::date"
DOC_DAY = (f"CASE WHEN d.date_status = 'parsed' AND d.date_precision = 'day' AND d.date_from = d.date_to "
           f"AND d.date_from BETWEEN {WINDOW} THEN d.date_from END")
DOC_STATUS = f"""CASE WHEN d.date_raw IS NULL OR d.date_status = 'missing' THEN 'missing'
                      WHEN d.date_status <> 'parsed' THEN 'unparseable'
                      WHEN d.date_precision <> 'day' OR d.date_from <> d.date_to THEN 'imprecise'
                      WHEN d.date_from NOT BETWEEN {WINDOW} THEN 'out_of_window'
                      ELSE 'usable' END"""
CARD = f"""'doc:' || lpad(d.id::text, 20, '0') AS doc_id, d.file_key, d.dataset,
           d.document_type AS doc_type_raw, t.doc_type_norm AS doc_type,
           {DOC_DAY} AS day, {DOC_STATUS} AS date_status"""
DOC_TYPE_JOIN = "LEFT JOIN z3ref.doc_type_map t ON t.document_type = d.document_type"
MONEY = "round({0}, 2)::text"     # numeric: exact, half away from zero, keeps 2 places, NULL stays NULL


def rows(pg, sql, params=None):
    with pg.cursor(row_factory=dict_row) as cur:
        return cur.execute(sql, params or {}).fetchall()


def iso(day):
    return None if day is None else day.isoformat()


def num(logical_id):
    return parse_source_id(logical_id)[1]


def page(found, limit, position_of, item):
    has_more = len(found) > limit
    found = found[:limit]
    return {"items": [item(r) for r in found], "has_more": has_more,
            "position": position_of(found[-1]) if has_more else None}


def card(r):
    return {"doc_id": r["doc_id"], "file_key": r["file_key"], "dataset": r["dataset"],
            "doc_type_raw": r["doc_type_raw"], "doc_type": r["doc_type"], "date": iso(r["day"]),
            "date_status": r["date_status"]}


def period(column, date_from, date_to, undated_only, p):
    """[from, to) on a usable day, or no usable day. Fills the parameters p, returns SQL."""
    first, end = parse_period(date_from, date_to, undated_only)
    if undated_only:
        return f"{column} IS NULL"
    if first is None:
        return "TRUE"
    p |= {"p_from": first, "p_to": end}
    return f"{column} >= %(p_from)s AND {column} < %(p_to)s"


def after_day_desc(after, p, day="s.day", sort_id="s.sid"):
    """Strictly after (day, id) in the order day desc NULLS LAST, id asc."""
    if after is None:
        return "TRUE"
    p["a_id"] = num(after[1])
    if after[0] is None:
        return f"{day} IS NULL AND {sort_id} > %(a_id)s"
    p["a_day"] = date.fromisoformat(after[0])
    return f"({day} < %(a_day)s OR ({day} = %(a_day)s AND {sort_id} > %(a_id)s) OR {day} IS NULL)"


def doc_exists(pg, doc_id):
    return bool(rows(pg, "SELECT 1 FROM z1.document WHERE id = %(id)s", {"id": num(doc_id)}))


# ======================================================================= D
def d1(pg, dataset=None, doc_type=None, date_from=None, date_to=None, undated_only=False, after=None):
    p, where = {}, ["TRUE"]
    if dataset is not None:
        where.append("d.dataset = %(dataset)s")
        p["dataset"] = dataset
    if doc_type is not None:
        where.append("t.doc_type_norm = %(doc_type)s")
        p["doc_type"] = normalize_text(doc_type)
    sql = f"""SELECT * FROM (SELECT d.id AS sid, {CARD} FROM z1.document d {DOC_TYPE_JOIN}
                             WHERE {' AND '.join(where)}) s
              WHERE {period('s.day', date_from, date_to, undated_only, p)} AND {after_day_desc(after, p)}
              ORDER BY s.day DESC NULLS LAST, s.sid LIMIT {PAGE + 1}"""
    return page(rows(pg, sql, p), PAGE, lambda r: [iso(r["day"]), r["doc_id"]], card)


def d2_events(pg, doc_id, after=None):
    p = {"id": num(doc_id), "a": num(after) if after else -1}
    sql = f"""SELECT 'event:' || lpad(e.id::text, 20, '0') AS event_id, e.headline
              FROM z1.event e
              WHERE e.id IN (SELECT s.event_id FROM z1.event_source s WHERE s.document_id = %(id)s)
                AND e.id > %(a)s
              ORDER BY e.id LIMIT {PAGE + 1}"""
    return page(rows(pg, sql, p), PAGE, lambda r: r["event_id"], dict)


def d2(pg, doc_id, events_after=None):
    found = rows(pg, f"""SELECT {CARD}, d.date_raw, left(d.full_text, 500) AS preview,
                                length(d.full_text) > 500 AS has_more_text, length(d.full_text) AS text_chars
                         FROM z1.document d {DOC_TYPE_JOIN} WHERE d.id = %(id)s""", {"id": num(doc_id)})
    if not found:
        return NOT_FOUND
    r = found[0]
    return {"status": "ok", **card(r), "date_raw": r["date_raw"], "preview": r["preview"],
            "has_more_text": r["has_more_text"], "text_chars": r["text_chars"],
            "values": v1(pg, doc_id, limit=PREVIEW_VALUES), "events": d2_events(pg, doc_id, events_after)}


def full_text(pg, doc_id):
    found = rows(pg, "SELECT full_text FROM z1.document WHERE id = %(id)s", {"id": num(doc_id)})
    if not found:
        return NOT_FOUND
    return {"status": "ok", "doc_id": doc_id, "text_chars": len(found[0]["full_text"]), "text": found[0]["full_text"]}


def d3(pg, doc_id, after=None):
    if not doc_exists(pg, doc_id):
        return NOT_FOUND
    p = {"id": num(doc_id)}
    keyset = "TRUE"
    if after is not None:
        missing, index, last = after
        p["a_id"] = num(last)
        if missing:
            keyset = "c.chunk_index IS NULL AND c.id > %(a_id)s"
        else:
            p["a_ix"] = index
            keyset = ("(c.chunk_index > %(a_ix)s OR (c.chunk_index = %(a_ix)s AND c.id > %(a_id)s) "
                      "OR c.chunk_index IS NULL)")
    sql = f"""SELECT 'chunk:' || lpad(c.id::text, 20, '0') AS chunk_id, 'doc:' || lpad(c.document_id::text, 20, '0') AS doc_id,
                     c.chunk_index, c.content, c.char_start, c.char_end, c.token_count
              FROM z1.chunk c WHERE c.document_id = %(id)s AND {keyset}
              ORDER BY c.chunk_index IS NULL, c.chunk_index, c.id LIMIT {CHUNK_PAGE + 1}"""
    return page(rows(pg, sql, p), CHUNK_PAGE,
                lambda r: [r["chunk_index"] is None, r["chunk_index"], r["chunk_id"]], dict)


# ======================================================================= V
def v1(pg, doc_id, value_type=None, after=None, limit=PAGE):
    if not doc_exists(pg, doc_id):
        return NOT_FOUND
    p = {"id": num(doc_id)}
    type_filter = "TRUE"
    if value_type is not None:
        type_filter, p["type"] = "v.value_type = %(type)s", normalize_value_type(value_type)
    keyset = "TRUE"
    if after is not None:
        p |= {"a_m": after[0], "a_v": after[1]}
        keyset = "(g.mentions < %(a_m)s OR (g.mentions = %(a_m)s AND g.value_id > %(a_v)s COLLATE \"C\"))"
    sql = f"""SELECT * FROM (SELECT mv.value_id, v.value_type AS type, v.value_norm AS text, count(*) AS mentions
                             FROM z3ref.mention_value mv JOIN z3ref.value v ON v.value_id = mv.value_id
                             WHERE mv.document_id = %(id)s AND {type_filter}
                             GROUP BY 1, 2, 3) g
              WHERE {keyset}
              ORDER BY g.mentions DESC, g.value_id COLLATE "C" LIMIT {limit + 1}"""
    return page(rows(pg, sql, p), limit, lambda r: [r["mentions"], r["value_id"]], dict)


def value_header(pg, value_id):
    found = rows(pg, """SELECT v.value_id, v.value_type AS type, v.value_norm AS text FROM z3ref.value v
                        WHERE v.value_id = %(v)s
                          AND EXISTS (SELECT 1 FROM z3ref.mention_value mv WHERE mv.value_id = v.value_id)""",
                 {"v": value_id})
    return found[0] if found else None


def v2(pg, value_id, dataset=None, date_from=None, date_to=None, undated_only=False, after=None, limit=PAGE):
    header = value_header(pg, value_id)
    if header is None:
        return NOT_FOUND
    p = {"v": value_id}
    ds = "TRUE"
    if dataset is not None:
        ds, p["dataset"] = "d.dataset = %(dataset)s", dataset
    sql = f"""SELECT * FROM (SELECT d.id AS sid, {CARD}, h.mentions
                             FROM (SELECT mv.document_id, count(*) AS mentions FROM z3ref.mention_value mv
                                   WHERE mv.value_id = %(v)s GROUP BY 1) h
                             JOIN z1.document d ON d.id = h.document_id {DOC_TYPE_JOIN}
                             WHERE {ds}) s
              WHERE {period('s.day', date_from, date_to, undated_only, p)} AND {after_day_desc(after, p)}
              ORDER BY s.day DESC NULLS LAST, s.sid LIMIT {limit + 1}"""
    result = page(rows(pg, sql, p), limit, lambda r: [iso(r["day"]), r["doc_id"]],
                  lambda r: {**card(r), "mentions": r["mentions"]})
    return {"status": "ok", **header, **result}


def v3(pg, value_id):
    header = value_header(pg, value_id)
    if header is None:
        return NOT_FOUND
    p = {"v": value_id}
    totals = rows(pg, """SELECT count(DISTINCT document_id) AS doc_count, count(*) AS mention_count
                         FROM z3ref.mention_value WHERE value_id = %(v)s""", p)[0]
    groups = rows(pg, f"""SELECT d.dataset, extract(year FROM {DOC_DAY})::int AS year, count(DISTINCT d.id) AS docs
                          FROM z1.document d
                          WHERE d.id IN (SELECT document_id FROM z3ref.mention_value WHERE value_id = %(v)s)
                          GROUP BY 1, 2
                          ORDER BY d.dataset COLLATE "C" NULLS LAST, year NULLS LAST""", p)
    return {"status": "ok", **header, **totals, "groups": [dict(g) for g in groups]}


# ======================================================================= K
EVENTS = f"""SELECT x.*,
                    CASE WHEN x.start_day IS NULL THEN 'undated'
                         WHEN x.event_end_date IS NULL THEN 'valid'
                         WHEN x.end_day IS NULL OR x.end_day < x.start_day THEN 'invalid'
                         ELSE 'valid' END AS interval,
                    coalesce(x.end_day, x.start_day) + 1 AS end_exclusive
             FROM (SELECT e.id AS sid, 'event:' || lpad(e.id::text, 20, '0') AS event_id, e.headline,
                          e.event_type AS type, e.location, e.narrative, e.event_date, e.event_end_date,
                          CASE WHEN e.event_date BETWEEN {WINDOW} THEN e.event_date END AS start_day,
                          CASE WHEN e.event_end_date BETWEEN {WINDOW} THEN e.event_end_date END AS end_day
                   FROM z1.event e) x"""


def event_item(r):
    return {"event_id": r["event_id"], "headline": r["headline"], "type": r["type"], "start": iso(r["start_day"]),
            "end": iso(r["end_day"]), "end_raw": iso(r["event_end_date"]), "interval": r["interval"],
            "location": r["location"]}


def k1(pg, mode, event_type=None, date_from=None, date_to=None, after=None):
    p = {}
    where = ["TRUE"]
    if event_type is not None:
        where.append("ev.type = %(type)s")
        p["type"] = event_type
    if mode == "range":
        first, end = parse_period(date_from, date_to, max_days=31)
        p |= {"p_from": first, "p_to": end}
        where.append("ev.interval = 'valid' AND ev.start_day < %(p_to)s AND ev.end_exclusive > %(p_from)s")
        order, position_of = "ev.start_day, ev.sid", (lambda r: [iso(r["start_day"]), r["event_id"]])
        if after is not None:
            p |= {"a_day": date.fromisoformat(after[0]), "a_id": num(after[1])}
            where.append("(ev.start_day > %(a_day)s OR (ev.start_day = %(a_day)s AND ev.sid > %(a_id)s))")
    else:
        where.append("ev.interval = %(iv)s")
        p["iv"] = "undated" if mode == "undated" else "invalid"
        order, position_of = "ev.sid", (lambda r: r["event_id"])
        if after is not None:
            where.append("ev.sid > %(a_id)s")
            p["a_id"] = num(after)
    sql = f"SELECT * FROM ({EVENTS}) ev WHERE {' AND '.join(where)} ORDER BY {order} LIMIT {PAGE + 1}"
    return page(rows(pg, sql, p), PAGE, position_of, event_item)


def k2(pg, event_id, participants_after=None, sources_after=None):
    found = rows(pg, f"SELECT * FROM ({EVENTS}) ev WHERE ev.sid = %(id)s", {"id": num(event_id)})
    if not found:
        return NOT_FOUND
    e = found[0]
    p = {"id": e["sid"], "pa": num(participants_after) if participants_after else -1,
         "sa": num(sources_after) if sources_after else -1}
    participants = rows(pg, f"""SELECT 'evp:' || lpad(id::text, 20, '0') AS participant_id, person_name AS name, role
                                FROM z1.event_participant WHERE event_id = %(id)s AND id > %(pa)s
                                ORDER BY id LIMIT {PAGE + 1}""", p)
    sources = rows(pg, f"""SELECT 'evs:' || lpad(id::text, 20, '0') AS source_id, file_key,
                                  document_ref_status AS doc_ref_status,
                                  CASE WHEN document_id IS NULL THEN NULL
                                       ELSE 'doc:' || lpad(document_id::text, 20, '0') END AS doc_id
                           FROM z1.event_source WHERE event_id = %(id)s AND id > %(sa)s
                           ORDER BY id LIMIT {PAGE + 1}""", p)
    return {"status": "ok", **event_item(e), "start_raw": iso(e["event_date"]), "narrative": e["narrative"],
            "participants": page(participants, PAGE, lambda r: r["participant_id"], dict),
            "sources": page(sources, PAGE, lambda r: r["source_id"], dict)}


# ======================================================================= F
TXN = f"""SELECT t.*, CASE WHEN t.transaction_date BETWEEN {WINDOW} THEN t.transaction_date END AS day,
                 CASE WHEN t.transaction_date IS NULL THEN 'missing'
                      WHEN t.transaction_date NOT BETWEEN {WINDOW} THEN 'out_of_window' ELSE 'usable' END AS date_status
          FROM z1.financial_transaction t"""


def txn_filter(dataset, date_from, date_to, undated_only, currency, category, p):
    where = [period("s.day", date_from, date_to, undated_only, p)]
    for column, name, value in (("s.dataset", "dataset", dataset), ("s.currency", "currency", currency),
                                ("s.merchant_category", "category", category)):
        if value is not None:
            where.append(f"{column} = %({name})s")
            p[name] = value
    return where


def f1(pg, dataset=None, date_from=None, date_to=None, undated_only=False, currency=None, category=None,
       doc_id=None, after=None):
    p = {}
    where = txn_filter(dataset, date_from, date_to, undated_only, currency, category, p)
    if doc_id is not None:
        if not doc_exists(pg, doc_id):
            return NOT_FOUND
        where.append("s.document_id = %(doc)s")
        p["doc"] = num(doc_id)
    where.append(after_day_desc(after, p, sort_id="s.id"))
    sql = f"""SELECT 'txn:' || lpad(s.id::text, 20, '0') AS txn_id, s.dataset, s.day, s.date_status,
                     {MONEY.format('s.amount')} AS amount, s.currency, s.merchant_name AS merchant,
                     s.merchant_category AS category, s.file_key,
                     CASE WHEN s.document_id IS NULL THEN NULL ELSE 'doc:' || lpad(s.document_id::text, 20, '0') END AS doc_id,
                     s.document_ref_status AS doc_ref_status
              FROM ({TXN}) s WHERE {' AND '.join(where)}
              ORDER BY s.day DESC NULLS LAST, s.id LIMIT {PAGE + 1}"""
    return page(rows(pg, sql, p), PAGE, lambda r: [iso(r["day"]), r["txn_id"]],
                lambda r: {**{k: v for k, v in r.items() if k != "day"}, "date": iso(r["day"])})


def f2(pg, dataset=None, date_from=None, date_to=None, undated_only=False, currency=None, category=None):
    p = {}
    where = txn_filter(dataset, date_from, date_to, undated_only, currency, category, p)
    sql = f"""SELECT s.dataset, to_char(s.day, 'YYYY-MM') AS month, s.currency, s.merchant_category AS category,
                     count(*) AS count, count(s.amount) AS known_amounts, count(*) - count(s.amount) AS missing_amounts,
                     {MONEY.format('sum(s.amount)')} AS sum
              FROM ({TXN}) s WHERE {' AND '.join(where)}
              GROUP BY 1, 2, 3, 4
              ORDER BY s.dataset COLLATE "C" NULLS LAST, month NULLS LAST, s.currency COLLATE "C" NULLS LAST,
                       s.merchant_category COLLATE "C" NULLS LAST"""
    return {"status": "ok", "groups": [dict(r) for r in rows(pg, sql, p)]}


OPERATIONS = {"d1": d1, "d2": d2, "text": full_text, "d3": d3, "v1": v1, "v2": v2, "v3": v3,
              "k1": k1, "k2": k2, "f1": f1, "f2": f2}
