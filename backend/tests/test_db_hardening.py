"""Security hardening of the data layer (S1-S4 of the database security pass)."""

from __future__ import annotations

import pytest

from daraji_backend.orchestrator.db import DB
from daraji_backend.orchestrator.pg import connect, require_tls


@pytest.fixture
def db(pg_schema):
    d = DB(*pg_schema)
    yield d
    d.close()


# S1: every DARAJI function runs with a fixed search_path (no lookup hijack through the caller's search_path)
def test_every_function_has_a_fixed_search_path(db):
    rows = db.conn.execute(
        """
        SELECT n.nspname || '.' || p.proname
        FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
        WHERE n.nspname IN (%s, 'daraji_admin')
          AND NOT EXISTS (SELECT 1 FROM unnest(p.proconfig) c WHERE c LIKE 'search_path=%%')
        """,
        (db.schema,),
    ).fetchall()
    assert rows == []


def test_no_function_is_security_definer(db):
    rows = db.conn.execute(
        """
        SELECT p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
        WHERE n.nspname IN (%s, 'daraji_admin') AND p.prosecdef
        """,
        (db.schema,),
    ).fetchall()
    assert rows == []


def test_hardened_functions_still_work(db):
    db.audit.append(None, "system", "hardening-check", {"ka": 'ბ"\\'})
    assert db.audit.verify_chain(full=True) == (True, None)


# S2: a remote database must use TLS
@pytest.mark.parametrize(
    "url",
    [
        "postgresql://postgres.ref:pw@aws-0-eu-central-1.pooler.supabase.com:5432/postgres",
        "postgresql://postgres.ref:pw@aws-0-eu-central-1.pooler.supabase.com:5432/postgres?sslmode=prefer",
        "postgresql://postgres.ref:pw@aws-0-eu-central-1.pooler.supabase.com:5432/postgres?sslmode=disable",
    ],
)
def test_remote_database_without_tls_is_refused(url):
    with pytest.raises(ValueError, match="sslmode"):
        require_tls(url)


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://postgres:postgres@127.0.0.1:54322/postgres",
        "postgresql://postgres.ref:pw@aws-0-eu-central-1.pooler.supabase.com:5432/postgres?sslmode=require",
        "postgresql://u:p@db.example.com:5432/postgres?sslmode=verify-full",
    ],
)
def test_local_or_tls_urls_are_accepted(url):
    require_tls(url)


def test_connect_checks_tls_before_opening():
    with pytest.raises(ValueError, match="sslmode"):
        connect("postgresql://u:p@db.example.com:5432/postgres", "daraji")


# S4: schema names reach SQL only as validated identifiers
@pytest.mark.parametrize("bad", ['x"; DROP SCHEMA daraji CASCADE; --', "Upper", "1abc", "", "a" * 64, "a-b"])
def test_bad_schema_names_are_rejected(pg_schema, bad):
    url, _ = pg_schema
    with pytest.raises(ValueError):
        connect(url, bad)


def test_unknown_sequence_name_is_rejected(db):
    with pytest.raises(KeyError):
        db.next_id("orders; DROP TABLE orders")


# S3: the photo upload accepts images only, and a bounded number of them
async def test_upload_refuses_non_image_content_type(h):
    order = await h.held()
    r = await h.api.post(
        f"/api/orders/{order.order_id}/photos", files=[("files", ("x.html", b"<script>alert(1)</script>", "text/html"))]
    )
    assert r.status_code == 415
    assert h.service.db.photos(order.order_id) == []


async def test_upload_refuses_too_many_files(h):
    order = await h.held()
    files = [("files", (f"p{i}.jpg", b"\xff\xd8\xff" + bytes([i]), "image/jpeg")) for i in range(7)]
    r = await h.api.post(f"/api/orders/{order.order_id}/photos", files=files)
    assert r.status_code == 413
    assert h.service.db.photos(order.order_id) == []
