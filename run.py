"""Runs one operation and prints its answer as JSON.

python run.py d1 --dataset DataSet9 --from 2005-01-01 --to 2006-01-01
python run.py d2 --doc doc:00000000000000000476
python run.py v2 --value val:1b2ba7f06d9b7316 --cursor <next_cursor from the previous page>
python run.py k1 --mode range --from 2005-01-01 --to 2005-02-01
python run.py --help
"""
import argparse
import json
import sys

from app import documents, events, transactions, values
from app.common import check_id, connect_mongo


def communication_record(db, record_id):
    """Simple loading of one phone record by its source ID."""
    check_id(record_id, "comm")
    return db.communication_records.find_one({"_id": record_id}) or {"status": "not_found"}


OPERATIONS = {
    "d1": documents.d1, "d2": documents.d2, "d3": documents.d3, "text": documents.full_text,
    "v1": values.v1, "v2": values.v2, "v3": values.v3,
    "k1": events.k1, "k2": events.k2,
    "f1": transactions.f1, "f2": transactions.f2,
    "call": communication_record,
}


def run_operation(db, operation, **arguments):
    """A wrong input returns an answer with the status error."""
    try:
        return OPERATIONS[operation](db, **arguments)
    except (ValueError, TypeError) as error:
        return {"status": "error", "error": str(error)}


def main():
    # SUPPRESS: options that the user did not write are not passed to the operation
    parser = argparse.ArgumentParser(argument_default=argparse.SUPPRESS)
    parser.add_argument("operation", choices=OPERATIONS)
    parser.add_argument("--doc", dest="doc_id", help="document ID (d2, d3, text, v1, f1)")
    parser.add_argument("--value", dest="value_id", help="value ID (v2, v3)")
    parser.add_argument("--event", dest="event_id", help="event ID (k2)")
    parser.add_argument("--record", dest="record_id", help="phone record ID (call)")
    parser.add_argument("--dataset")
    parser.add_argument("--doc-type")
    parser.add_argument("--value-type")
    parser.add_argument("--event-type")
    parser.add_argument("--mode", help="range, undated or invalid_interval (k1)")
    parser.add_argument("--from", dest="date_from", help="first day, YYYY-MM-DD")
    parser.add_argument("--to", dest="date_to", help="the day after the last day, YYYY-MM-DD")
    parser.add_argument("--undated-only", action="store_true")
    parser.add_argument("--currency")
    parser.add_argument("--category")
    parser.add_argument("--cursor")
    parser.add_argument("--events-cursor", help="next events in d2")
    parser.add_argument("--participants-cursor", help="next participants in k2")
    parser.add_argument("--sources-cursor", help="next sources in k2")
    arguments = vars(parser.parse_args())

    answer = run_operation(connect_mongo(), arguments.pop("operation"), **arguments)
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(answer, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
