"""Normalization rules of Z3, section 4 of the assignment.

One implementation for both sides: the MongoDB build uses it directly and the SQL checks read
its results from a helper table in PostgreSQL (PostgreSQL has no Unicode casefold), so both
systems work with exactly the same normalized texts and value IDs.
"""
import unicodedata

# The Unicode version is part of the rule (NFKC and casefold change between versions).
UNICODE_VERSION = unicodedata.unidata_version

SUPPORTED_VALUE_TYPES = ("person", "organization", "location", "email_address", "phone_number")


def normalize_text(raw):
    """Value text / document type, in this exact order:
    1. remove U+0000
    2. Unicode NFKC
    3. trim and collapse every whitespace run (str.isspace) into one ASCII space
    4. Unicode casefold
    An empty result is no value -> None.  'Alice\\tSMITH' -> 'alice smith', 'Straße' -> 'strasse'.
    """
    if raw is None:
        return None
    text = raw.replace("\x00", "")
    text = unicodedata.normalize("NFKC", text)
    text = " ".join(text.split())
    text = text.casefold()
    return text or None


def normalize_value_type(raw):
    """Entity type: trim + lower case. Returns the normalized type, also for unsupported types
    (they are kept outside the confirmed value links); None if nothing is left."""
    if raw is None:
        return None
    value_type = raw.strip().lower()
    return value_type or None


def is_supported_type(value_type):
    return value_type in SUPPORTED_VALUE_TYPES
