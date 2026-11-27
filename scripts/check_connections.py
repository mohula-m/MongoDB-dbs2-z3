"""Checks that both databases answer: MongoDB (Z3) and PostgreSQL (Z1).

    python scripts/check_connections.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from z3.config import mongo_client, mongo_db, pg_connect  # noqa: E402

ok = True
try:
    client = mongo_client(serverSelectionTimeoutMS=3000)
    info = client.server_info()
    print(f"MongoDB    OK  version {info['version']}, database '{mongo_db(client).name}'")
except Exception as error:
    ok = False
    print(f"MongoDB    FAIL {error}")

try:
    with pg_connect(connect_timeout=3) as pg:
        version = pg.execute("SHOW server_version").fetchone()[0]
        documents = pg.execute("SELECT count(*) FROM z1.document").fetchone()[0]
    print(f"PostgreSQL OK  version {version}, z1.document = {documents:,} rows")
except Exception as error:
    ok = False
    print(f"PostgreSQL FAIL {error}")

sys.exit(0 if ok else 1)
