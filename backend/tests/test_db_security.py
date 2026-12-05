"""D07: the Supabase API roles (anon, authenticated) get nothing; every app table has RLS on."""

from __future__ import annotations

import psycopg
import pytest
from psycopg import sql

from daraji_backend.orchestrator.db import DB

APP_TABLES = [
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
]


@pytest.fixture
def db(pg_schema):
    d = DB(*pg_schema)
    yield d
    d.close()


def test_rls_is_on_for_every_app_table(db):
    rows = db.conn.execute(
        "SELECT relname, relrowsecurity FROM pg_class WHERE relnamespace = %s::regnamespace AND relkind = 'r'",
        (db.schema,),
    ).fetchall()
    assert dict(rows) == {t: True for t in APP_TABLES}


@pytest.mark.parametrize("role", ["anon", "authenticated"])
@pytest.mark.parametrize("table", APP_TABLES)
def test_api_roles_cannot_read_app_tables(db, role, table):
    with db.conn.transaction():
        db.conn.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
        query = sql.SQL("SELECT 1 FROM {}.{} LIMIT 1").format(sql.Identifier(db.schema), sql.Identifier(table))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with db.conn.transaction():  # savepoint: keeps the outer transaction usable
                db.conn.execute(query)


@pytest.mark.parametrize("role", ["anon", "authenticated"])
def test_api_roles_cannot_use_the_installer(db, role):
    with db.conn.transaction():
        db.conn.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with db.conn.transaction():
                db.conn.execute("SELECT daraji_admin.install_schema('evil')")


def test_default_schema_is_private():
    from daraji_backend.config import Settings

    assert Settings(_env_file=None).DB_SCHEMA == "daraji"
