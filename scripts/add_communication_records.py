"""Adds the 14th layer (communication_records, 128 rows) to the Z1 PostgreSQL database.

Z1 imported 13 layers; Z3 needs this one too. The file comes from the same Hugging Face revision
and is checked by its SHA-256 before anything is written. Safely repeatable: the table is dropped
and loaded again in ONE transaction (sql/z1_communication_record.sql).

Run:  venv\\Scripts\\python.exe scripts\\add_communication_records.py
"""
import hashlib
import math
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from z3.config import ROOT, pg_connect  # noqa: E402

LAYER = "data/communication_records"
PATH = "data/communication_records/communication_records-00000-of-00001.parquet"
SHA256 = "a141c3718414c26778bd0042c3c91f4540b2e61ddc2a0b82ebabd43f1a0f15e9"   # from the revision's file tree
SOURCE_FILE_ID = 57                       # Z1 numbered its 56 files 1..56 (manifest order)
FILE = ROOT.parent / "dbs2-z1" / "data" / "upstream" / PATH


def number(value, name):
    """double -> exact Decimal through its shortest text (same rule as Z1 money()). NULL stays NULL."""
    if value is None:
        return None
    if math.isnan(value) or math.isinf(value):
        raise ValueError(f"{name} is not a finite number: {value}")
    return Decimal(repr(value))


def call_date(raw):
    """-> (day or None, Z1 status). Only an exact ISO day is parsed, e.g. '03-15' has no year -> unparsed."""
    if raw is None:
        return None, "missing"
    try:
        return date.fromisoformat(raw.strip()), "parsed"
    except ValueError:
        return None, "unparsed"


def main():
    data = FILE.read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256:
        sys.exit(f"STOP: {FILE} does not match the expected SHA-256")
    rows = pq.read_table(FILE).to_pylist()

    with pg_connect() as conn, conn.cursor() as cur:            # ONE transaction
        cur.execute((ROOT / "sql" / "z1_communication_record.sql").read_text(encoding="utf-8"))
        cur.execute("DELETE FROM z1.source_file WHERE id = %s OR path = %s", (SOURCE_FILE_ID, PATH))
        cur.execute("INSERT INTO z1.source_file (id, layer, path, sha256) VALUES (%s, %s, %s, %s)",
                    (SOURCE_FILE_ID, LAYER, PATH, SHA256))
        doc_by_key = dict(cur.execute(
            "SELECT file_key, id FROM z1.document WHERE file_key = ANY(%s)",
            ([r["file_key"] for r in rows],)).fetchall())

        for r in rows:
            doc_id = doc_by_key.get(r["file_key"])
            day, day_status = call_date(r["call_date"])
            cur.execute(
                "INSERT INTO z1.communication_record VALUES "
                "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (r["id"], r["file_key"], doc_id, "resolved" if doc_id is not None else "not_found",
                 r["dataset"], r["record_type"], r["call_date"], day, day_status, r["call_time"],
                 number(r["duration_minutes"], "duration_minutes"), r["duration_seconds"], r["direction"],
                 r["location_code"], r["location_resolved"], r["number_called"], r["destination"],
                 r["provider"], r["account_name"],
                 date.fromisoformat(r["billing_period_start"]), date.fromisoformat(r["billing_period_end"]),
                 number(r["charge"], "charge"), r["rate_period"], r["is_international"], r["source_page"],
                 r["extraction_model"], r["extraction_confidence"], SOURCE_FILE_ID))

        count, resolved, parsed = cur.execute(
            "SELECT count(*), count(document_id), count(call_date) FROM z1.communication_record").fetchone()
    print(f"z1.communication_record: read {len(rows)}, loaded {count}, "
          f"document resolved {resolved}, call date parsed {parsed}")
    if count != len(rows):
        sys.exit("STOP: row count differs")


if __name__ == "__main__":
    main()
