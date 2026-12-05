"""Postgres-ის კავშირი (ლოკალური ან Supabase)."""
from __future__ import annotations

import re

import psycopg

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
    """autocommit: ყოველი ბრძანება თავისთავად commit-დება; რამდენიმე ბრძანება → conn.transaction().

    prepare_threshold=None: Supabase-ის pooler (transaction mode) prepared statement-ებს ვერ იტანს.
    """
    validate_schema(schema)
    conn = psycopg.connect(url, autocommit=True, prepare_threshold=None, connect_timeout=10)
    use_schema(conn, schema)
    return conn
