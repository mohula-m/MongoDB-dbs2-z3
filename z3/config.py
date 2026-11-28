"""Connections to MongoDB (this project) and PostgreSQL (Z1). Settings come from .env, never from code."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

# Source snapshot of the whole input (Hugging Face kabasshouse/epstein-data).
SOURCE_REPO = "kabasshouse/epstein-data"
SOURCE_REVISION = "133ef9f0a539fafc270cde8fa8638dc38d89968d"


def env(name, default=None):
    value = os.environ.get(name, default)
    if value is None:
        raise RuntimeError(f"{name} is not set - copy .env.example to .env and fill it in")
    return value


def mongo_client(**kwargs):
    from pymongo import MongoClient
    return MongoClient(host="localhost", port=int(env("MONGO_PORT", "27017")),
                       username=env("MONGO_USER"), password=env("MONGO_PASSWORD"),
                       authSource="admin", **kwargs)


def mongo_db(client=None):
    """The working database of Z3 (name from MONGO_DB)."""
    return (client or mongo_client())[env("MONGO_DB", "dbs2_z3")]


def pg_connect(**kwargs):
    """Connection to the Z1 database: migration source and SQL checks. Z3 reads schema z1 and writes
    only its own helper schema z3ref (normalized values for the SQL checks) and the 14th layer."""
    import psycopg
    return psycopg.connect(host=env("POSTGRES_HOST", "localhost"), port=env("POSTGRES_PORT", "5433"),
                           dbname=env("POSTGRES_DB", "dbs2"), user=env("POSTGRES_USER", "postgres"),
                           password=env("POSTGRES_PASSWORD"), **kwargs)
