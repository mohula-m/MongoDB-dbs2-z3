"""Logical IDs of Z3.

Source objects: '<namespace>:<20-digit zero-padded source id>', e.g. 'doc:00000000000000012345'.
- The namespace keeps a document ID apart from the same number of an event.
- Zero padding makes the binary (byte) order of the strings equal to the numeric order, so
  "ties are broken by the logical ID compared binary ascending" means the same thing in MongoDB
  (string comparison without collation is binary) and in PostgreSQL (COLLATE "C").
- Python int is exact, the source 64-bit number never passes through a float / JS Number.

SQL form of the same ID:  'doc:' || lpad(id::text, 20, '0')

Extracted values: 'val:' + first hex characters of SHA-256 over (type, normalized text).
Deterministic, the same in MongoDB and in the SQL checks; collisions are checked at build time.
"""
import hashlib

ID_WIDTH = 20  # max bigint 9223372036854775807 has 19 digits

NAMESPACES = {
    "doc",            # documents
    "chunk",          # chunks
    "mention",        # entities (one source mention)
    "person",         # persons register
    "kge",            # kg_entities
    "kgr",            # kg_relationships
    "event",          # derived_events
    "evp",            # event_participants
    "evs",            # event_sources
    "txn",            # financial_transactions
    "comm",           # communication_records
    "curated",        # curated_docs
    "file",           # provenance/files
}

VALUE_ID_HEX = 16      # 64 bits of the hash; raised by the build if a collision appears
_SEPARATOR = "\x1f"    # unit separator; whitespace, so it can never stay in a normalized text


class InvalidId(ValueError):
    pass


def source_id(namespace, number):
    if namespace not in NAMESPACES:
        raise InvalidId(f"unknown namespace {namespace!r}")
    if isinstance(number, bool) or not isinstance(number, int):
        raise InvalidId(f"source id must be an exact int, got {type(number).__name__}")
    if not 0 <= number < 10 ** ID_WIDTH:
        raise InvalidId(f"source id out of range: {number}")
    return f"{namespace}:{number:0{ID_WIDTH}d}"


def parse_source_id(logical_id, namespace=None):
    """'doc:000…12345' -> ('doc', 12345). Checks the namespace if given. Raises InvalidId."""
    if not isinstance(logical_id, str) or ":" not in logical_id:
        raise InvalidId(f"not a logical id: {logical_id!r}")
    ns, digits = logical_id.split(":", 1)
    if ns not in NAMESPACES or len(digits) != ID_WIDTH or not digits.isascii() or not digits.isdigit():
        raise InvalidId(f"not a logical id: {logical_id!r}")
    if namespace is not None and ns != namespace:
        raise InvalidId(f"expected a {namespace!r} id, got {logical_id!r}")
    return ns, int(digits)


def value_id(value_type, normalized_text, hex_chars=VALUE_ID_HEX):
    digest = hashlib.sha256(f"{value_type}{_SEPARATOR}{normalized_text}".encode("utf-8")).hexdigest()
    return f"val:{digest[:hex_chars]}"


def assign_value_ids(pairs, hex_chars=VALUE_ID_HEX):
    """{(type, text): value_id} for all distinct pairs. Raises if two pairs share one ID,
    so the build can stop and use a longer hash instead of silently merging two values."""
    seen = {}
    for pair in set(pairs):
        vid = value_id(*pair, hex_chars=hex_chars)
        other = seen.setdefault(vid, pair)
        if other != pair:
            raise ValueError(f"value id collision {vid}: {other!r} vs {pair!r}")
    return {pair: vid for vid, pair in seen.items()}
