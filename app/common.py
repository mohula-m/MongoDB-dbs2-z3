"""Things that all scripts need: connections, IDs, normalization, dates, money and the cursor."""
import base64
import hashlib
import json
import os
import re
import unicodedata
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row
from pymongo import MongoClient

SOURCE_REVISION = "133ef9f0a539fafc270cde8fa8638dc38d89968d"
VALUE_TYPES = ["person", "organization", "location", "email_address", "phone_number"]
FIRST_DAY = datetime(1900, 1, 1)
LAST_DAY = datetime(2026, 12, 31)
PAGE = 20                               # items on one page

load_dotenv()                           # reads the file .env


# ------------------------------------------------------------ connections

def connect_mongo(database=None):
    client = MongoClient("localhost", int(os.environ["MONGO_PORT"]),
                         username=os.environ["MONGO_USER"], password=os.environ["MONGO_PASSWORD"])
    return client[database or os.environ["MONGO_DB"]]


def connect_postgres(database=None):
    """The database of Z1. Every row is returned as a dictionary."""
    return psycopg.connect(host=os.environ["POSTGRES_HOST"], port=os.environ["POSTGRES_PORT"],
                           dbname=database or os.environ["POSTGRES_DB"], user=os.environ["POSTGRES_USER"],
                           password=os.environ["POSTGRES_PASSWORD"], row_factory=dict_row)


# ------------------------------------------------------------ IDs

def make_id(name, number):
    """make_id("doc", 12345) -> "doc:00000000000000012345"

    With the name, document 5 is not the same as event 5.
    With the zeros, texts are sorted like numbers.
    """
    if number is None:
        return None
    return f"{name}:{number:020d}"


def make_value_id(value_type, text):
    """The same type and text always give the same ID."""
    code = hashlib.sha256(f"{value_type}\x1f{text}".encode()).hexdigest()
    return "val:" + code[:16]


def check_id(text, name):
    """Error if the user gave something else than a complete ID."""
    form = "val:[0-9a-f]{16}" if name == "val" else name + ":[0-9]{20}"
    if not re.fullmatch(form, text):
        raise ValueError(f"wrong ID: {text}")


# ------------------------------------------------------------ normalization

def normalize_text(text):
    """'Alice  SMITH ' -> 'alice smith'. Nothing left -> None."""
    if text is None:
        return None
    text = text.replace("\x00", "")               # 1. remove the character U+0000
    text = unicodedata.normalize("NFKC", text)    # 2. one form of the same characters
    text = " ".join(text.split())                 # 3. only single spaces, none at the ends
    text = text.casefold()                        # 4. small letters (also ß -> ss)
    return text or None


def normalize_type(value_type):
    """' Person ' -> 'person'. Not a supported type -> None."""
    value_type = value_type.strip().lower()
    if value_type in VALUE_TYPES:
        return value_type
    return None


# ------------------------------------------------------------ dates

def check_day(day):
    """Can we use this day? Returns the day (or None) and the status."""
    if day is None:
        return None, "missing"
    if day < FIRST_DAY or day > LAST_DAY:
        return None, "out_of_window"
    return day, "usable"


def text_to_day(text):
    try:
        return datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        raise ValueError(f"wrong day: {text}, it must be YYYY-MM-DD")


def day_to_text(day):
    if day is None:
        return None
    return day.strftime("%Y-%m-%d")


def date_filter(date_from, date_to, undated_only=False):
    """Condition for the period [from, to), for undated_only, or {} without a date filter."""
    if undated_only and (date_from or date_to):
        raise ValueError("undated_only cannot be used with a period")
    if undated_only:
        return {"date": None}
    if not date_from and not date_to:
        return {}
    if not date_from or not date_to:
        raise ValueError("a period needs both days")
    if text_to_day(date_from) >= text_to_day(date_to):
        raise ValueError("the first day must be before the last day")
    return {"date": {"$gte": text_to_day(date_from), "$lt": text_to_day(date_to)}}


# ------------------------------------------------------------ money

def money_to_text(amount):
    """Decimal128 -> "12.30". A missing amount stays None, it is not zero."""
    if amount is None:
        return None
    number = amount.to_decimal().quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return str(abs(number)) if number == 0 else str(number)      # never "-0.00"


# ------------------------------------------------------------ pages and cursors

def make_page(db, operation, query, items, page_size, sort_fields):
    """We always read one item more than the page needs. If it is there, a next page exists.

    The cursor is a bookmark: it remembers the last item of this page (only the fields
    that decide the order), and also the operation, the filters and the import it belongs to.
    """
    has_more = len(items) > page_size
    items = items[:page_size]
    next_cursor = None
    if has_more:
        last_item = {field: items[-1][field] for field in sort_fields}
        next_cursor = make_cursor(db, operation, query, last_item)
    return {"items": items, "has_more": has_more, "next_cursor": next_cursor}


def make_cursor(db, operation, query, last_item):
    content = [operation, str(query), read_import_id(db), last_item]
    return base64.urlsafe_b64encode(json.dumps(content).encode()).decode()


def read_cursor(db, operation, query, cursor):
    """Returns the last item of the previous page."""
    try:
        old_operation, old_query, old_import, last_item = json.loads(base64.urlsafe_b64decode(cursor))
    except (ValueError, TypeError):
        raise ValueError("this is not a cursor")
    if [old_operation, old_query, old_import] != [operation, str(query), read_import_id(db)]:
        raise ValueError("the cursor belongs to another operation, other filters or an older import")
    return last_item


def read_import_id(db):
    return db.import_info.find_one({"_id": "import"})["import_id"]


def after_date(last_date, id_field, last_id):
    """Next page of D1, V2 and F1: newest date first, without a date last, then the ID."""
    if last_date is None:
        return {"date": None, id_field: {"$gt": last_id}}
    day = text_to_day(last_date)
    return {"$or": [
        {"date": {"$lt": day}},                         # older
        {"date": day, id_field: {"$gt": last_id}},      # the same day, but a bigger ID
        {"date": None},                                 # without a date
    ]}
