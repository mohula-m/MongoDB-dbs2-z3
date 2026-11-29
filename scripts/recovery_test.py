"""Practical proof of the recovery after a source fix of one transaction amount (section 9).

Works on test copies only - the original Z1 table and the working MongoDB model are not changed:
  - PostgreSQL: z3test.financial_transaction = a copy of z1.financial_transaction (the test source)
  - MongoDB:    database z3_recovery_test = a copy of the transactions (+ validators and indexes)
Steps: pick a known amount, change it in the test source by +12.34, run the recovery, compare F1 / F2,
run the recovery again. Expected: the same number of transactions, the sum of its F2 group changes by
exactly 12.34, no other group changes, and the second recovery changes nothing.
Both copies are dropped at the end.

Run:  venv\\Scripts\\python.exe scripts\\recovery_test.py      -> checks/recovery_result.txt
"""
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

from bson import CodecOptions
from bson.raw_bson import RawBSONDocument

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from z3 import ops, schema  # noqa: E402
from z3.config import mongo_client, mongo_db, pg_connect  # noqa: E402
from z3.recover import refresh_transactions  # noqa: E402

TEST_SOURCE = "z3test.financial_transaction"
TEST_DB = "z3_recovery_test"
DELTA = Decimal("12.34")

lines, failures = [], []


def say(text):
    print(text)
    lines.append(text)


def check(name, ok):
    say(f"{'OK ' if ok else 'BAD'} {name}")
    if not ok:
        failures.append(name)


def pick_transaction(pg):
    """A known amount in a usable month whose F2 group has at least 3 transactions (smallest id)."""
    return pg.execute("""
        WITH t AS (SELECT id, dataset, currency, merchant_category AS category, amount,
                          date_trunc('month', transaction_date)::date AS month
                   FROM z1.financial_transaction
                   WHERE transaction_date BETWEEN '1900-01-01' AND '2026-12-31')
        SELECT id, dataset, currency, category, amount, month FROM t
        WHERE amount IS NOT NULL AND category IS NOT NULL
          AND (dataset, currency, category, month) IN
              (SELECT dataset, currency, category, month FROM t GROUP BY 1, 2, 3, 4 HAVING count(*) >= 3)
        ORDER BY id LIMIT 1""").fetchone()


def f2_groups(db):
    """{(dataset, month, currency, category): group} of the whole F2 answer."""
    return {(g["dataset"], g["month"], g["currency"], g["category"]): g for g in ops.run(db, "f2")["groups"]}


def f1_items(db, currency, category, month):
    """All F1 items of one month, currency and category (every page)."""
    next_month = date(month.year + month.month // 12, month.month % 12 + 1, 1)
    args = {"currency": currency, "category": category,
            "date_from": month.isoformat(), "date_to": next_month.isoformat()}
    items, cursor = [], None
    while True:
        page = ops.run(db, "f1", **args, **({"cursor": cursor} if cursor else {}))
        items += page["items"]
        if not page["has_more"]:
            return items
        cursor = page["next_cursor"]


def make_test_copies(pg, client):
    pg.execute("DROP SCHEMA IF EXISTS z3test CASCADE")
    pg.execute("CREATE SCHEMA z3test")
    pg.execute(f"CREATE TABLE {TEST_SOURCE} AS TABLE z1.financial_transaction")
    pg.commit()
    client.drop_database(TEST_DB)
    test_db = client[TEST_DB]
    schema.create_collections(test_db)                       # the same validators as the real model
    work = mongo_db(client)
    test_db.build_meta.insert_one(work.build_meta.find_one({"_id": "current"}))
    # byte-exact copy (raw BSON); an aggregation $merge would reorder the fields of every document
    raw = CodecOptions(document_class=RawBSONDocument)
    test_db.transactions.insert_many(work.get_collection("transactions", codec_options=raw).find())
    schema.create_indexes(test_db)
    return test_db


def drop_test_copies(pg, client):
    pg.rollback()
    pg.execute("DROP SCHEMA IF EXISTS z3test CASCADE")
    pg.commit()
    client.drop_database(TEST_DB)


def main():
    client = mongo_client()
    with pg_connect() as pg:
        try:
            db = make_test_copies(pg, client)
            t = pick_transaction(pg)
            txn_id = f"txn:{t[0]:020d}"
            group_key = (t[1], t[5].strftime("%Y-%m"), t[2], t[3])
            say(f"transaction {txn_id}, amount {t[4]}, F2 group {group_key}, change +{DELTA}")

            r = refresh_transactions(pg, db, TEST_SOURCE)
            say(f"recovery before the fix: {r}")
            check("the copy equals the test source before the fix (nothing modified)", r["modified"] == 0)

            before_f2 = f2_groups(db)
            before_f1 = f1_items(db, t[2], t[3], t[5])

            pg.execute(f"UPDATE {TEST_SOURCE} SET amount = amount + %s WHERE id = %s", (DELTA, t[0]))
            pg.commit()
            r = refresh_transactions(pg, db, TEST_SOURCE)
            say(f"recovery after the fix:  {r}")
            check("exactly one transaction modified, none inserted or deleted",
                  (r["modified"], r["inserted"], r["deleted"]) == (1, 0, 0))

            after_f2 = f2_groups(db)
            after_f1 = f1_items(db, t[2], t[3], t[5])
            old, new = before_f2[group_key], after_f2[group_key]
            say(f"F2 group sum {old['sum']} -> {new['sum']}, count {old['count']} -> {new['count']}")
            check("F2: the group sum changed by exactly the difference",
                  Decimal(new["sum"]) - Decimal(old["sum"]) == DELTA)
            check("F2: the group count, known and missing amounts are the same",
                  [old[k] for k in ("count", "known_amounts", "missing_amounts")] ==
                  [new[k] for k in ("count", "known_amounts", "missing_amounts")])
            check("F2: no other group changed",
                  {k: g for k, g in before_f2.items() if k != group_key} ==
                  {k: g for k, g in after_f2.items() if k != group_key})
            changed = [(a, b) for a, b in zip(before_f1, after_f1) if a != b]
            check("F1: the same transactions, only this one amount differs by the difference",
                  len(before_f1) == len(after_f1) and len(changed) == 1 and changed[0][0]["txn_id"] == txn_id
                  and Decimal(changed[0][1]["amount"]) - Decimal(changed[0][0]["amount"]) == DELTA)

            r = refresh_transactions(pg, db, TEST_SOURCE)
            say(f"recovery repeated:       {r}")
            check("repeated recovery changes nothing", r["modified"] == 0 and f2_groups(db) == after_f2)
        finally:
            drop_test_copies(pg, client)
    say("test copies dropped (z3test schema, z3_recovery_test database)")
    say("RESULT: " + ("recovery proven" if not failures else f"{len(failures)} check(s) failed"))
    (ROOT / "checks" / "recovery_result.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
