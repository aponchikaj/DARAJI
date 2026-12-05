"""Postgres connection (local or Supabase)."""

from __future__ import annotations

import re

import psycopg

STATEMENT_TIMEOUT = "15s"  # nothing in DARAJI should take longer; a stuck query must not freeze the demo
IDLE_TX_TIMEOUT = "30s"
APP_NAME = "daraji-orchestrator"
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
    conn.execute("SELECT set_config('statement_timeout', %s, false)", (STATEMENT_TIMEOUT,))
    conn.execute("SELECT set_config('idle_in_transaction_session_timeout', %s, false)", (IDLE_TX_TIMEOUT,))
    conn.execute("SELECT set_config('application_name', %s, false)", (APP_NAME,))
    use_schema(conn, schema)
    return conn


MIGRATIONS_MISSING = (
    "Database migrations are missing (no daraji_admin.install_schema). "
    "Local: run `supabase db reset` from the repo root. Hosted: `supabase db push`."
)


def install_schema(conn: psycopg.Connection, schema: str) -> int:
    """Create or upgrade the app tables in `schema` from the migration step registry. Returns steps applied."""
    validate_schema(schema)
    try:
        return conn.execute("SELECT daraji_admin.install_schema(%s)", (schema,)).fetchone()[0]
    except (psycopg.errors.InvalidSchemaName, psycopg.errors.UndefinedFunction) as exc:
        raise RuntimeError(MIGRATIONS_MISSING) from exc
