"""Common shapes of the answers (section 4 'Stránkovanie a veľké údaje')."""

NOT_FOUND = {"status": "not_found"}


class InvalidInput(ValueError):
    """Invalid input returns an error (not an empty list and not not_found)."""


def make_page(rows, limit, position_of, encode_position):
    """Read limit + 1 rows from the database and pass them here.
    -> {'items', 'has_more', 'next_cursor'}; the last page has has_more=False, next_cursor=None."""
    has_more = len(rows) > limit
    items = rows[:limit]
    next_cursor = encode_position(position_of(items[-1])) if has_more else None
    return {"items": items, "has_more": has_more, "next_cursor": next_cursor}
