"""D05: the database refuses order writes that break the rules, even if Python has a bug."""

from __future__ import annotations

import psycopg
import pytest

from daraji_backend.contracts import OrderState as S
from daraji_backend.orchestrator.db import DB
from daraji_backend.orchestrator.state import TRANSITIONS
from tests.test_db_pg import mandate, order


@pytest.fixture
def db(pg_schema):
    d = DB(*pg_schema)
    yield d
    d.close()


def test_allowed_transition_passes(db):
    mandate(db)
    o = order(state=S.HELD)
    db.save_order(o)
    o.state = S.INSPECTING
    db.save_order(o)
    assert db.get_order("ORD-1").state == S.INSPECTING


def test_illegal_transition_is_refused(db):
    mandate(db)
    o = order(state=S.CAPTURED)
    db.save_order(o)
    o.state = S.HELD  # money already captured: cannot go back to held
    with pytest.raises(psycopg.errors.CheckViolation, match="not an allowed transition"):
        db.save_order(o)


def test_same_state_upsert_is_fine(db):
    mandate(db)
    o = order(state=S.HELD)
    db.save_order(o)
    o.warning = "TBC completion failed"
    db.save_order(o)
    assert db.get_order("ORD-1").warning == "TBC completion failed"


def test_one_active_payment_per_mandate(db):
    mandate(db)
    db.save_order(order("ORD-1", S.HELD, "p1"))
    with pytest.raises(psycopg.errors.UniqueViolation, match="orders_one_active_payment"):
        db.save_order(order("ORD-2", S.PAYMENT_CREATED, "p2"))


def test_finished_orders_do_not_block_a_new_payment(db):
    mandate(db)
    db.save_order(order("ORD-1", S.CAPTURED, "p1"))
    db.save_order(order("ORD-2", S.HELD, "p2"))  # no error


def test_one_open_checkout_per_mandate(db):
    mandate(db)
    db.save_order(order("ORD-1", S.CHECKOUT_READY, None))
    with pytest.raises(psycopg.errors.UniqueViolation, match="orders_one_open_checkout"):
        db.save_order(order("ORD-2", S.APPROVAL_PENDING, None))


def test_confirmed_amount_cannot_exceed_total(db):
    mandate(db)
    o = order()
    o.confirmed_amount = o.total + 1
    with pytest.raises(psycopg.errors.CheckViolation, match="orders_amounts_valid"):
        db.save_order(o)


def test_database_transitions_equal_python(db):
    rows = db.conn.execute("SELECT from_state, to_state FROM daraji_admin.order_transitions").fetchall()
    in_db = {(f, t) for f, t in rows}
    in_python = {(f.value, t.value) for f, targets in TRANSITIONS.items() for t in targets}
    assert in_db == in_python
