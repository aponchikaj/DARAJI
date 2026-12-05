"""Schema step 130: SQL lookups that replaced whole-table scans in Python, their indexes, and connection recovery.

- DB.checkout_in_use / DB.recent_spend give the same answers as the old loops over every order.
- Their partial indexes (orders_checkout_key, orders_spend_at) and audit_log_action_seq are used at volume, and the
  plan check has teeth (drop the index -> it disappears from the plan).
- The audit log follows a reopened connection; a failed reconnect backs off instead of blocking every request.
- Checkpoint signatures are verified once per row and key; a bad one is never cached.
"""

from __future__ import annotations

import json
import time
from datetime import timedelta
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

from daraji_backend.audit import log as audit_log
from daraji_backend.contracts import OrderState as S
from daraji_backend.orchestrator import db as dbm
from daraji_backend.orchestrator.db import DB
from daraji_backend.orchestrator.service import SPEND_STATES

MIGRATION = Path(__file__).resolve().parents[2] / "supabase" / "migrations" / "20261206180000_query_indexes.sql"


def _quoted(states) -> str:
    return ", ".join("'" + s + "'" for s in states)


def test_state_lists_match_service_queries_and_migration():
    assert set(dbm.SPEND_STATE_NAMES) == {s.value for s in SPEND_STATES}
    assert set(dbm.CHECKOUT_FREE_STATES) == {S.DENIED.value, S.PAYMENT_FAILED.value}
    text = MIGRATION.read_text()
    assert "state in (" + _quoted(dbm.SPEND_STATE_NAMES) + ")" in text
    assert "state not in (" + _quoted(dbm.CHECKOUT_FREE_STATES) + ")" in text
    assert "state IN (" + _quoted(dbm.SPEND_STATE_NAMES) + ")" in dbm.RECENT_SPEND
    assert "state NOT IN (" + _quoted(dbm.CHECKOUT_FREE_STATES) + ")" in dbm.CHECKOUT_IN_USE


# --- same answers as the old Python loops ---------------------------------------------------------------------


def _old_checkout_in_use(h, checkout_jwt):
    from daraji_backend.ap2 import mandates

    claims = mandates.jwt.decode(checkout_jwt, options={"verify_signature": False})
    key = (claims.get("merchant_id"), claims.get("checkout_id"))
    for o in h.service.db.list_orders():
        if o.state in (S.DENIED, S.PAYMENT_FAILED):
            continue
        if o.checkout_jwt == checkout_jwt or (o.merchant_id, o.checkout_id) == key:
            return o
    return None


def _old_recent_spend(h, now):
    hour = day = 0.0
    for o in h.service.db.list_orders(states=SPEND_STATES):
        age = now - (o.payment_created_at or o.created_at)
        if age <= timedelta(days=1):
            day += o.total
            if age <= timedelta(hours=1):
                hour += o.total
    return round(hour, 2), round(day, 2)


async def test_checkout_in_use_matches_the_old_scan(h):
    held = await h.held("A-101")
    used = h.service._checkout_in_use(held.checkout_jwt)
    old = _old_checkout_in_use(h, held.checkout_jwt)
    assert used is not None and used.order_id == held.order_id == old.order_id
    fresh = h.checkout("merchant_a", "A-102")
    assert h.service._checkout_in_use(fresh) is None and _old_checkout_in_use(h, fresh) is None
    assert h.service._checkout_in_use("not.a.jwt") is None


async def test_denied_order_frees_its_checkout(h):
    m = h.mandate(max_amount=50)  # P1 denies anything dearer
    token = h.checkout("merchant_a", "A-101")
    order = await h.service.request_purchase(m, token)
    assert order.state == S.DENIED
    assert h.service._checkout_in_use(token) is None and _old_checkout_in_use(h, token) is None


async def test_recent_spend_matches_the_old_scan_across_windows(h):
    a = await h.held("A-101")
    b = await h.held("A-103")
    db = h.service.db
    b.payment_created_at -= timedelta(hours=2)  # inside the day window only
    db.save_order(b)
    c = await h.held("A-201")
    c.payment_created_at -= timedelta(days=2)  # outside both
    db.save_order(c)
    now = h.service.clock()
    shifts = (timedelta(0), timedelta(minutes=59), timedelta(hours=3), timedelta(days=1, hours=1), -timedelta(days=3))
    for shift in shifts:
        assert db.recent_spend(now + shift) == _old_recent_spend(h, now + shift), shift
    assert h.service._recent_spend() == (round(a.total, 2), round(a.total + b.total, 2))


async def test_spend_at_follows_the_json_on_every_write(h):
    order = await h.held("A-101")
    db = h.service.db

    def spend_at():
        return db.conn.execute("SELECT spend_at FROM orders WHERE order_id=%s", (order.order_id,)).fetchone()[0]

    assert spend_at() == order.payment_created_at
    order.payment_created_at -= timedelta(minutes=7)
    db.save_order(order)
    assert spend_at() == order.payment_created_at


# --- plans at volume ---------------------------------------------------------------------------------------------

N = 3000


@pytest.fixture
def volume_db(pg_schema):
    d = DB(*pg_schema)
    c = d.conn
    c.execute(
        "INSERT INTO mandates (mandate_id, status, data) SELECT 'MND-' || i, 'active', "
        "jsonb_build_object('mandate_id', 'MND-' || i, 'status', 'active') FROM generate_series(1, %s) AS i",
        (N,),
    )
    c.execute(
        "INSERT INTO orders (order_id, mandate_id, state, data) "
        "SELECT 'ORD-' || i, 'MND-' || i, st.s, jsonb_build_object('order_id', 'ORD-' || i, 'mandate_id', "
        "'MND-' || i, 'state', st.s, 'total', 100, 'merchant_id', 'merchant_a', 'checkout_id', 'CO-' || i, "
        "'created_at', (now() - i * interval '10 minutes')::text) "
        "FROM generate_series(1, %s) AS i, "
        "LATERAL (SELECT CASE WHEN i %% 10 = 0 THEN 'DENIED' ELSE 'CAPTURED' END AS s) AS st",
        (N,),
    )
    c.execute(
        "SELECT count(*) FROM generate_series(1, %s) AS i, LATERAL audit_append('ORD-' || (i %% 100 + 1), 'seed', "
        "CASE WHEN i %% 97 = 0 THEN 'decision' ELSE 'state' END, '{}') AS a",
        (2 * N,),
    )
    c.execute("ANALYZE")
    yield d
    d.close()


def _plan(db, query, args):
    return json.dumps(db.conn.execute("EXPLAIN (FORMAT JSON) " + query, args).fetchone()[0])


TRUST = "SELECT ts, actor, action, detail FROM audit_log WHERE seq > %s AND action = ANY(%s) ORDER BY seq"
PLAN_CASES = [
    ("orders_checkout_key", dbm.CHECKOUT_IN_USE, ("merchant_a", "CO-77")),
    ("orders_spend_at", dbm.RECENT_SPEND, ("2026-12-06T10:00:00Z", "2026-12-05T11:00:00Z")),
    ("audit_log_action_seq", TRUST, (0, ["reserve_failed", "decision"])),
]


@pytest.mark.parametrize(("index", "query", "args"), PLAN_CASES, ids=[c[0] for c in PLAN_CASES])
def test_lookup_uses_its_index_and_the_check_has_teeth(volume_db, index, query, args):
    before = _plan(volume_db, query, args)
    assert index in before and "Seq Scan" not in before, before
    volume_db.conn.execute(sql.SQL("DROP INDEX ") + sql.Identifier(volume_db.schema, index))
    volume_db.conn.execute("ANALYZE")
    assert index not in _plan(volume_db, query, args)


def test_volume_lookups(volume_db):
    assert volume_db.conn.execute("SELECT count(*) FROM orders WHERE spend_at IS NULL").fetchone()[0] == 0

    def holder(merchant_id, checkout_id):  # seed rows are not full Order models: read the raw row
        row = volume_db.conn.execute(dbm.CHECKOUT_IN_USE, (merchant_id, checkout_id)).fetchone()
        return row[0]["order_id"] if row else None

    assert holder("merchant_a", "CO-77") == "ORD-77"
    assert holder("merchant_a", "CO-70") is None  # DENIED frees it
    assert holder("merchant_b", "CO-77") is None


# --- connection recovery -----------------------------------------------------------------------------------------


def _kill_backend(db: DB) -> None:
    from tests.conftest import TEST_DATABASE_URL

    pid = db.conn.info.backend_pid
    with psycopg.connect(TEST_DATABASE_URL, autocommit=True) as admin:
        admin.execute("SELECT pg_terminate_backend(%s)", (pid,))


def test_audit_reconnects_after_the_server_drops_the_connection(pg_schema):
    db = DB(*pg_schema)
    try:
        db.audit.append(None, "test", "before", {})
        _kill_backend(db)
        with pytest.raises(psycopg.OperationalError):
            db.audit.entries()  # this call fails: the server closed the connection
        # the next audit-only call (GET /api/audit, /api/health) reopens it
        assert [e["action"] for e in db.audit.entries()] == ["before"]
        assert db.audit.verify_chain(full=True) == (True, None)
    finally:
        db.close()


def test_failed_reconnect_backs_off_instead_of_retrying_every_call(pg_schema, monkeypatch):
    db = DB(*pg_schema)
    try:
        calls = []

        def refuse(url, schema="public"):
            calls.append(url)
            raise psycopg.OperationalError("connection refused")

        monkeypatch.setattr(dbm, "connect", refuse)
        _kill_backend(db)
        with pytest.raises(psycopg.OperationalError):
            db.get_order("ORD-1")  # the dead connection
        with pytest.raises(psycopg.OperationalError):
            db.get_order("ORD-1")  # one reconnect attempt, refused
        t = time.perf_counter()
        for _ in range(5):
            with pytest.raises(psycopg.OperationalError, match="backoff"):
                db.get_order("ORD-1")
        assert len(calls) == 1 and time.perf_counter() - t < 0.5
        monkeypatch.undo()
        db._retry_at = 0.0  # backoff over: the next call reconnects
        assert db.get_order("ORD-1") is None
    finally:
        db.close()


# --- checkpoint signature cache -----------------------------------------------------------------------------------


def test_checkpoint_signatures_are_verified_once_and_bad_ones_never_cached(pg_schema, monkeypatch):
    from daraji_backend.ap2 import mandates

    db = DB(*pg_schema)
    try:
        for i in range(3):
            db.audit.append(None, "test", "a" + str(i), {})
            audit_log.checkpoint_now(db.audit)
        real_verify, count = mandates.verify, []

        def counting(*a, **kw):
            count.append(1)
            return real_verify(*a, **kw)

        monkeypatch.setattr(mandates, "verify", counting)
        audit_log._good_signatures.clear()
        assert audit_log.verify_checkpoints(db.audit) == (True, None)
        assert len(count) == 3
        assert audit_log.verify_checkpoints(db.audit) == (True, None)
        assert len(count) == 3  # all three came from the cache
        cp = audit_log.latest_checkpoint(db.audit)
        bad = {**cp, "signature": cp["signature"][:-4] + "AAAA"}
        assert audit_log.check_checkpoint_signature(bad, db.audit.schema) is not None
        assert audit_log.check_checkpoint_signature(bad, db.audit.schema) is not None
        assert len(count) == 5  # a failure is checked again every time
    finally:
        db.close()
