"""View Calendar: K1 list of events, K2 detail of an event."""
from app.common import PAGE, check_id, date_filter, day_to_text, make_page, read_cursor, text_to_day


def make_event_card(row):
    return {
        "event_id": row["_id"],
        "headline": row["headline"],
        "type": row["type"],
        "start": day_to_text(row["start"]),
        "end": day_to_text(row["end"]),
        "end_raw": row["end_raw"],
        "interval_state": row["interval_state"],
        "location": row["location"],
    }


def k1(db, mode, event_type=None, date_from=None, date_to=None, cursor=None):
    """K1: mode "range" = events in a period of at most 31 days,
    modes "undated" and "invalid_interval" = events that cannot be in the calendar."""
    if mode == "range":
        period = date_filter(date_from, date_to)           # checks both days
        if not period:
            raise ValueError("mode range needs a period")
        first_day, end_day = period["date"]["$gte"], period["date"]["$lt"]
        if (end_day - first_day).days > 31:
            raise ValueError("the period can have at most 31 days")
        # the event starts before the end of the period and ends after its beginning
        query = {"interval_state": "valid", "start": {"$lt": end_day}, "end_exclusive": {"$gt": first_day}}
        order = [("start", 1), ("_id", 1)]
        sort_fields = ["start", "event_id"]
    elif mode in ["undated", "invalid_interval"]:
        if date_from or date_to:
            raise ValueError(f"mode {mode} has no period")
        query = {"interval_state": mode}
        order = [("_id", 1)]
        sort_fields = ["event_id"]
    else:
        raise ValueError("mode must be range, undated or invalid_interval")
    if event_type is not None:
        query["type"] = event_type

    after = {}
    if cursor:
        last = read_cursor(db, "k1", query, cursor)
        after = {"_id": {"$gt": last["event_id"]}}
        if mode == "range":
            last_start = text_to_day(last["start"])
            after = {"$or": [{"start": {"$gt": last_start}}, {"start": last_start, **after}]}

    not_shown = {"narrative": 0, "participants": 0, "sources": 0}         # they are only in the detail (K2)
    rows = db.events.find({"$and": [query, after]}, not_shown).sort(order).limit(PAGE + 1)
    items = [make_event_card(row) for row in rows]
    return make_page(db, "k1", query, items, PAGE, sort_fields)


def array_page(name, last_id):
    """Only one page of an array: items with a bigger ID than last_id, at most 21 of them."""
    next_items = {"$filter": {"input": f"${name}", "as": "item", "cond": {"$gt": ["$$item.id", last_id]}}}
    return {"$slice": [next_items, PAGE + 1]}


def k2(db, event_id, participants_cursor=None, sources_cursor=None):
    """K2: detail of an event. Participants and sources are stored inside it, each list has its own pages."""
    check_id(event_id, "event")
    query = {"_id": event_id}
    last_participant = last_source = ""                    # every ID is bigger than an empty text
    if participants_cursor:
        last_participant = read_cursor(db, "k2 participants", query, participants_cursor)["id"]
    if sources_cursor:
        last_source = read_cursor(db, "k2 sources", query, sources_cursor)["id"]

    event = db.events.find_one(query, {
        "headline": 1, "type": 1, "start": 1, "start_raw": 1, "end": 1, "end_raw": 1, "interval_state": 1,
        "location": 1, "narrative": 1,
        "participants": array_page("participants", last_participant),
        "sources": array_page("sources", last_source),
    })
    if event is None:
        return {"status": "not_found"}
    return {
        **make_event_card(event),
        "start_raw": event["start_raw"],
        "narrative": event["narrative"],
        "participants": make_page(db, "k2 participants", query, event["participants"], PAGE, ["id"]),
        "sources": make_page(db, "k2 sources", query, event["sources"], PAGE, ["id"]),
    }
