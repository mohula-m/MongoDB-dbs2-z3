"""Recovery after a fix in the source (PostgreSQL Z1 = the source of truth).

Batch and repeatable: every source row overwrites its MongoDB copy by _id (ReplaceOne, upsert),
copies whose source row is gone are deleted. Running it again changes nothing (modified = 0).

Transactions: nothing else depends on an amount - F1 and F2 are computed when they are read,
so refreshing the transactions collection is the whole recovery.

Run:  venv\\Scripts\\python.exe -m z3.recover transactions
"""
import sys

from pymongo import ReplaceOne

from z3.build import read, transaction_doc
from z3.config import mongo_db, pg_connect


def refresh_transactions(pg, db, table="z1.financial_transaction"):
    """Make db.transactions equal to the source table. -> counts of what changed."""
    docs = [transaction_doc(t) for t in read(pg, f"SELECT * FROM {table}")]
    written = db.transactions.bulk_write([ReplaceOne({"_id": d["_id"]}, d, upsert=True) for d in docs],
                                         ordered=False)
    deleted = db.transactions.delete_many({"_id": {"$nin": [d["_id"] for d in docs]}})
    return {"source_rows": len(docs), "modified": written.modified_count,
            "inserted": written.upserted_count, "deleted": deleted.deleted_count}


def main():
    if sys.argv[1:] != ["transactions"]:
        sys.exit("usage: python -m z3.recover transactions")
    with pg_connect() as pg:
        print(refresh_transactions(pg, mongo_db()))


if __name__ == "__main__":
    main()
