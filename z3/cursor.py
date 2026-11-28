"""Keyset cursors.

A cursor holds the sort key of the last item of the previous page, plus a fingerprint of the
operation, its filters and the data snapshot. A cursor from another filter, order or snapshot
is refused instead of returning a wrong continuation. The next page is read with a query
"strictly after this position" on the index - never skip() and never the whole history in the client.

The position must be JSON-native (str / int / bool / None); dates are passed as 'YYYY-MM-DD'.
"""
import base64
import hashlib
import json


class InvalidCursor(ValueError):
    pass


def _fingerprint(operation, params, snapshot):
    blob = json.dumps([operation, params, snapshot], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def encode(operation, params, snapshot, position):
    body = {"f": _fingerprint(operation, params, snapshot), "p": position}
    raw = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode(token, operation, params, snapshot):
    """-> position, or None for the first page. Raises InvalidCursor."""
    if token is None:
        return None
    try:
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
        body = json.loads(raw)
        fingerprint, position = body["f"], body["p"]
    except (ValueError, KeyError, TypeError):
        raise InvalidCursor("cursor is not readable")
    if fingerprint != _fingerprint(operation, params, snapshot):
        raise InvalidCursor("cursor belongs to other filters, order or snapshot")
    return position


def _body(token):
    raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
    return json.loads(raw)


def position_of(token):
    """Logical position held by a cursor (for the checks: it must equal the SQL boundary)."""
    return _body(token)["p"]


def with_position(token, position):
    """The same cursor (same operation, filters, snapshot) moved to another logical position.
    Used only by the checks and the benchmark to open a deep page; its preparation is measured apart."""
    body = _body(token)
    body["p"] = position
    raw = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
