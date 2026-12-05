"""Postgres connection (local or Supabase)."""

from __future__ import annotations

import re

import psycopg

TRANSACTION_POOLER = re.compile(r"pooler\.supabase\.com:6543|:6543/")
_SCHEMA_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def validate_schema(schema: str) -> str:
    if not _SCHEMA_RE.match(schema):
        raise ValueError(f"invalid schema name {schema!r}")
    return schema


def use_schema(conn: psycopg.Connection, schema: str) -> None:
    validate_schema(schema)
    conn.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
    conn.execute(f'SET search_path TO "{schema}"')


def connect(url: str, schema: str = "public") -> psycopg.Connection:
    """autocommit: every statement commits on its own; several statements -> conn.transaction().

    Needs a direct connection or Supabase's session pooler (port 5432). The transaction pooler (port 6543)
    may run each statement on a different server connection, so SET search_path would not stick and data
    could land in the wrong schema; it is refused here. prepare_threshold=None keeps poolers happy anyway.
    """
    if TRANSACTION_POOLER.search(url):
        raise ValueError(
            "DATABASE_URL points at the Supabase transaction pooler (:6543). "
            "Use the direct connection or the session pooler (:5432)."
        )
    validate_schema(schema)
    conn = psycopg.connect(url, autocommit=True, prepare_threshold=None, connect_timeout=10)
    use_schema(conn, schema)
    return conn
