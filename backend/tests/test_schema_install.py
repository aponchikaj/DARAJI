"""D03: the schema comes from supabase/migrations via daraji_admin.install_schema()."""

from __future__ import annotations

import psycopg
import pytest
from psycopg import sql

from daraji_backend.contracts import OrderState
from daraji_backend.orchestrator.db import DB
from daraji_backend.orchestrator.pg import connect, install_schema

TABLES = {
    "mandates",
    "orders",
    "photos",
    "audit_log",
    "audit_checkpoints",
    "llm_calls",
    "chat_sessions",
    "product_index",
    "kb_chunk",
    "user_preferences",
    "profiles",
    "addresses",
    "payment_methods",
    "notifications",
    "notification_settings",
    "watchlist",
    "disputes",
    "support_tickets",
    "ticket_messages",
    "merchant_reviews",
    "consents",
    "data_requests",
}


def tables(conn: psycopg.Connection, schema: str) -> set[str]:
    rows = conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = %s", (schema,)).fetchall()
    return {r[0] for r in rows}


def test_db_start_installs_all_tables(pg_schema):
    url, schema = pg_schema
    d = DB(url, schema)
    assert tables(d.conn, schema) == TABLES
    d.close()


def test_install_is_idempotent(pg_schema):
    url, schema = pg_schema
    conn = connect(url, schema)
    assert install_schema(conn, schema) >= 2
    assert install_schema(conn, schema) == 0
    conn.close()


def test_reinstall_after_schema_dropped(pg_schema):
    url, schema = pg_schema
    conn = connect(url, schema)
    install_schema(conn, schema)
    conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
    assert install_schema(conn, schema) >= 2
    assert tables(conn, schema) == TABLES
    conn.close()


def test_state_check_lists_every_order_state(pg_schema):
    url, schema = pg_schema
    d = DB(url, schema)
    condef = d.conn.execute(
        "SELECT pg_get_constraintdef(c.oid) FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid "
        "WHERE t.relname = 'orders' AND t.relnamespace = %s::regnamespace AND c.contype = 'c' "
        "AND pg_get_constraintdef(c.oid) LIKE %s",
        (schema, "%state = ANY%"),
    ).fetchone()[0]
    for s in OrderState:
        assert f"'{s.value}'" in condef, s
    d.close()


def test_jsonb_copy_must_match_columns(pg_schema):
    url, schema = pg_schema
    d = DB(url, schema)
    d.conn.execute(
        """INSERT INTO mandates (mandate_id, status, data) VALUES ('M1', 'active', '{"mandate_id":"M1","status":"active"}')"""
    )
    with pytest.raises(psycopg.errors.CheckViolation):
        d.conn.execute(
            "INSERT INTO orders (order_id, mandate_id, state, data) VALUES "
            """('O1', 'M1', 'HELD', '{"order_id":"O1","mandate_id":"M1","state":"CAPTURED"}')"""
        )
    d.close()


def test_sql_installer_rejects_bad_schema_name(pg_schema):
    url, schema = pg_schema
    conn = connect(url, schema)
    with pytest.raises(psycopg.errors.RaiseException, match="invalid schema name"):
        conn.execute("SELECT daraji_admin.install_schema('Bad;name')")
    conn.close()


def test_missing_installer_gives_clear_error(pg_schema):
    from daraji_backend.orchestrator import pg

    _, schema = pg_schema

    class FakeConn:
        def execute(self, *_a, **_k):
            raise psycopg.errors.UndefinedFunction("function daraji_admin.install_schema(unknown) does not exist")

    with pytest.raises(RuntimeError, match="supabase db reset"):
        pg.install_schema(FakeConn(), schema)


def test_every_foreign_key_column_is_indexed(pg_schema):
    url, schema = pg_schema
    d = DB(url, schema)
    missing = d.conn.execute(
        """
        SELECT c.conrelid::regclass::text, a.attname
        FROM pg_constraint c
        JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY (c.conkey)
        WHERE c.contype = 'f' AND c.connamespace = %s::regnamespace
          AND NOT EXISTS (
            SELECT 1 FROM pg_index i WHERE i.indrelid = c.conrelid AND i.indkey[0] = a.attnum
          )
        """,
        (schema,),
    ).fetchall()
    assert missing == []
    d.close()


def test_database_doc_lists_the_real_tables(pg_schema):
    from pathlib import Path

    doc = (Path(__file__).resolve().parents[2] / "docs" / "DATABASE.md").read_text(encoding="utf-8")
    url, schema = pg_schema
    d = DB(url, schema)
    for table in tables(d.conn, schema):
        assert f"    {table} {{" in doc, f"{table} missing from the ERD in docs/DATABASE.md"
    d.close()
