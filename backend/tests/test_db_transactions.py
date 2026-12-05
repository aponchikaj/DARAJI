"""Pipelined DB.transaction(): error paths, nesting, concurrency, dropped connections."""

from __future__ import annotations

import threading

import psycopg
import pytest

from daraji_backend.contracts import OrderState as S
from daraji_backend.orchestrator.db import DB
from tests.test_db_pg import mandate, order


@pytest.fixture
def db(pg_schema):
    d = DB(*pg_schema)
    yield d
    d.close()


def test_constraint_error_inside_rolls_back_everything_and_connection_stays_usable(db):
    mandate(db)
    db.save_order(order("ORD-1", S.CAPTURED, "p1"))
    o = db.get_order("ORD-1")
    o.state = S.HELD  # illegal: CAPTURED -> HELD
    with pytest.raises(psycopg.errors.CheckViolation):
        with db.transaction():
            db.audit.append("ORD-1", "policy", "before-violation")
            db.save_order(o)
    assert db.get_order("ORD-1").state == S.CAPTURED
    assert db.audit.entries("ORD-1") == []  # the audit row in the same transaction is gone too
    db.audit.append("ORD-1", "policy", "after")  # connection still works
    assert db.audit.verify_chain(full=True) == (True, None)


def test_nested_transaction_uses_a_savepoint(db):
    mandate(db)
    db.save_order(order("ORD-1", S.HELD, "p1"))
    with db.transaction():
        db.audit.append("ORD-1", "policy", "outer")
        with pytest.raises(RuntimeError):
            with db.transaction():
                db.audit.append("ORD-1", "policy", "inner")
                raise RuntimeError("inner fails")
    assert [e["action"] for e in db.audit.entries("ORD-1")] == ["outer"]
    assert db.audit.verify_chain(full=True) == (True, None)


def test_concurrent_state_changes_from_separate_connections_keep_one_chain(pg_schema):
    url, schema = pg_schema
    setup = DB(url, schema)
    for i in range(4):
        mandate(setup, f"MND-{i}")
        setup.save_order(order(f"ORD-{i}", S.HELD, f"p{i}", f"MND-{i}"))
    errors: list[Exception] = []

    def worker(i: int) -> None:
        try:
            d = DB(url, schema)
            o = d.get_order(f"ORD-{i}")
            for step in (S.INSPECTING, S.HUMAN_REVIEW, S.CAPTURED):
                o.state = step
                with d.transaction():
                    d.save_order(o)
                    d.audit.append(o.order_id, "worker", "state", {"to": step.value})
            d.close()
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert errors == []
    assert all(setup.get_order(f"ORD-{i}").state == S.CAPTURED for i in range(4))
    assert len(setup.audit.entries(limit=1000)) == 12
    assert setup.audit.verify_chain(full=True) == (True, None)
    setup.close()


def test_connection_killed_inside_transaction_then_recovers(pg_schema):
    url, schema = pg_schema
    d = DB(url, schema)
    mandate(d)
    pid = d.conn.execute("SELECT pg_backend_pid()").fetchone()[0]
    with pytest.raises(psycopg.OperationalError):
        with d.transaction():
            with psycopg.connect(url, autocommit=True) as admin:
                admin.execute("SELECT pg_terminate_backend(%s)", (pid,))
            d.audit.append(None, "system", "lost")
    assert d.get_mandate("MND-1").mandate_id == "MND-1"  # reconnected
    assert d.audit.entries() == []  # the write in the killed transaction never committed
    d.close()
