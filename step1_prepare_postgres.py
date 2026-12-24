"""Step 1: prepares PostgreSQL. The 13 layers imported in Z1 are not changed.

1. adds the 14th layer (communication_records), it was not a part of Z1
2. creates the helper schema z3 for the SQL checks: normalized values and three views

Run:  python step1_prepare_postgres.py        (about 3 minutes, can be repeated)
"""
import urllib.request
from datetime import date
from decimal import Decimal
from pathlib import Path

import pyarrow.parquet as parquet

from app.common import (SOURCE_REVISION, VALUE_TYPES, connect_postgres, make_value_id, normalize_text,
                        normalize_type)

FILE_NAME = "communication_records-00000-of-00001.parquet"
FILE = Path("data") / FILE_NAME
URL = ("https://huggingface.co/datasets/kabasshouse/epstein-data/resolve/"
       f"{SOURCE_REVISION}/data/communication_records/{FILE_NAME}")


def add_communication_records(pg):
    if not FILE.exists():
        FILE.parent.mkdir(exist_ok=True)
        urllib.request.urlretrieve(URL, FILE)
    rows = parquet.read_table(FILE).to_pylist()

    pg.execute(Path("sql/communication_record.sql").read_text())
    for row in rows:
        # link to the document: the same file_key
        document = pg.execute("SELECT id FROM z1.document WHERE file_key = %s", [row["file_key"]]).fetchone()
        row["document_id"] = document["id"] if document else None
        row["document_ref_status"] = "resolved" if document else "not_found"

        # date: the original text stays in call_date_raw, "03-15" has no year and cannot be used
        row["call_date_raw"] = row["call_date"]
        row["call_date"] = None
        row["call_date_status"] = "missing"
        if row["call_date_raw"] is not None:
            try:
                row["call_date"] = date.fromisoformat(row["call_date_raw"])
                row["call_date_status"] = "parsed"
            except ValueError:
                row["call_date_status"] = "unparsed"

        # money and minutes: exact decimal numbers, the text of the number is used, not the float
        for name in ["charge", "duration_minutes"]:
            if row[name] is not None:
                row[name] = Decimal(str(row[name]))

        columns = ", ".join(row)
        places = ", ".join(f"%({name})s" for name in row)
        pg.execute(f"INSERT INTO z1.communication_record ({columns}) VALUES ({places})", row)
    print("communication_records:", len(rows))


def prepare_values(pg):
    """PostgreSQL cannot do the normalization from chapter 4 (it has no casefold).
    So Python does it and saves the results into two tables for the SQL checks."""
    pg.execute(Path("sql/helper_tables.sql").read_text())

    texts = pg.execute("""SELECT DISTINCT entity_type, value FROM z1.entity_mention
                          WHERE lower(trim(entity_type)) = ANY(%s)""", [VALUE_TYPES]).fetchall()
    known_values = {}
    with pg.cursor().copy("COPY z3.value_map FROM STDIN") as copy:
        for row in texts:
            value_type = normalize_type(row["entity_type"])
            text = normalize_text(row["value"])
            if value_type is None or text is None:
                continue
            value_id = make_value_id(value_type, text)
            # two different values must never have the same ID
            if known_values.setdefault(value_id, (value_type, text)) != (value_type, text):
                raise RuntimeError(f"collision of {value_id}, use a longer ID")
            copy.write_row([row["entity_type"], row["value"], value_id, value_type, text])

    doc_types = pg.execute("SELECT DISTINCT document_type FROM z1.document WHERE document_type IS NOT NULL").fetchall()
    for row in doc_types:
        pg.execute("INSERT INTO z3.doc_type_map VALUES (%s, %s)",
                   [row["document_type"], normalize_text(row["document_type"])])
    print("values:", len(known_values), " document types:", len(doc_types))

    pg.execute(Path("sql/helper_views.sql").read_text())


def main():
    with connect_postgres() as pg:         # one transaction: everything or nothing
        add_communication_records(pg)
        prepare_values(pg)
    print("done")


if __name__ == "__main__":
    main()
