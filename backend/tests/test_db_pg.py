"""B05: orders, mandates, photos on Postgres."""

from __future__ import annotations

import threading
from datetime import UTC, date, datetime

import psycopg
import pytest

from daraji_backend.contracts import CheckoutClaims, CheckoutItem, Decision, MandateTerms, OpenMandate, Order, Verdict
from daraji_backend.contracts import OrderState as S
from daraji_backend.orchestrator.db import DB

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


@pytest.fixture
def db(pg_schema):
    d = DB(*pg_schema)
    yield d
    d.close()


def mandate(db, mid="MND-1"):
    m = OpenMandate(
        mandate_id=mid,
        created_at=NOW,
        status="active",
        jwt="eyJ.x.y",
        terms=MandateTerms(max_amount=300, deadline=date(2026, 12, 11), description_ka="ყურსასმენი"),
    )
    db.save_mandate(m)
    return m


def order(oid="ORD-1", state=S.HELD, pay_id="emu1", mandate_id="MND-1"):
    co = CheckoutClaims(
        checkout_id="CO-1",
        merchant_id="merchant_a",
        reservation_id="R-1",
        total=129.0,
        delivery_by=date(2026, 12, 7),
        items=[
            CheckoutItem(product_id="A-101", name="Sonic S1", category="headphones", unit_price=129.0, old_price=159.0)
        ],
    )
    return Order(
        order_id=oid,
        mandate_id=mandate_id,
        state=state,
        merchant_id="merchant_a",
        checkout_id="CO-1",
        checkout_jwt="jwt",
        checkout=co,
        total=129.0,
        pay_id=pay_id,
        created_at=NOW,
        updated_at=NOW,
        held_at=NOW,
        decision=Decision(outcome="ALLOW", failed_rules=[], reasons_ka=["კარგია"]),
        verdict=Verdict(product_match="match", damage="none", evidence_quality="clear", confidence=0.9),
        receipts=["r1", "r2"],
        history=[{"from": "A", "to": "B"}],
    )


def test_mandate_roundtrip(db):
    m = mandate(db)
    assert db.get_mandate("MND-1") == m
    m.status = "closed"
    db.save_mandate(m)
    assert db.get_mandate("MND-1").status == "closed"
    assert db.get_mandate("nope") is None


def test_order_roundtrip_keeps_nested_models_and_datetimes(db):
    mandate(db)
    o = order()
    db.save_order(o)
    back = db.get_order("ORD-1")
    assert back == o
    assert back.held_at == NOW and back.checkout.delivery_by == date(2026, 12, 7)
    assert back.decision.reasons_ka == ["კარგია"]


def test_upsert_updates_state_column(db):
    mandate(db)
    o = order()
    db.save_order(o)
    o.state = S.CAPTURED
    db.save_order(o)
    assert db.get_order("ORD-1").state == S.CAPTURED
    assert db.conn.execute("SELECT state FROM orders WHERE order_id='ORD-1'").fetchone()[0] == "CAPTURED"


def test_get_by_pay_id(db):
    mandate(db)
    db.save_order(order())
    assert db.get_order_by_pay_id("emu1").order_id == "ORD-1"
    assert db.get_order_by_pay_id("missing") is None


def test_list_orders_filters(db):
    mandate(db)
    mandate(db, "MND-2")
    db.save_order(order("ORD-1", S.HELD, "p1"))
    db.save_order(order("ORD-2", S.CAPTURED, "p2"))
    db.save_order(order("ORD-3", S.HELD, "p3", "MND-2"))
    assert [o.order_id for o in db.list_orders()] == ["ORD-1", "ORD-2", "ORD-3"]
    assert [o.order_id for o in db.list_orders({S.HELD})] == ["ORD-1", "ORD-3"]
    assert [o.order_id for o in db.list_orders({S.HELD, S.CAPTURED}, mandate_id="MND-1")] == ["ORD-1", "ORD-2"]
    assert db.list_orders({S.DENIED}) == []


def test_pay_id_unique(db):
    mandate(db)
    db.save_order(order("ORD-1", pay_id="same"))
    with pytest.raises(psycopg.errors.UniqueViolation):
        db.save_order(order("ORD-2", pay_id="same"))


def test_order_requires_existing_mandate(db):
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        db.save_order(order(mandate_id="MND-404"))


def test_invalid_state_rejected_by_database(db):
    mandate(db)
    db.save_order(order())
    with pytest.raises(psycopg.errors.CheckViolation):
        db.conn.execute("UPDATE orders SET state='PAID_TWICE' WHERE order_id='ORD-1'")


def test_photos(db):
    mandate(db)
    mandate(db, "MND-2")
    db.save_order(order("ORD-1", pay_id="p1"))
    db.save_order(order("ORD-2", pay_id="p2", mandate_id="MND-2"))
    db.add_photo("ORD-1", "abc", "/p/1.jpg", NOW.isoformat())
    db.add_photo("ORD-2", "abc", "/p/2.jpg", NOW.isoformat())
    db.add_photo("ORD-2", "def", "/p/3.jpg", NOW.isoformat())
    assert sorted(db.photo_orders("abc")) == ["ORD-1", "ORD-2"]
    assert [p["sha256"] for p in db.photos("ORD-2")] == ["abc", "def"]


def test_sequences_start_at_1001_and_are_unique_across_connections(pg_schema):
    first = DB(*pg_schema)
    assert first.next_id("order") == 1001 and first.next_id("mandate") == 1001
    got, lock = [], threading.Lock()

    def take():
        d = DB(*pg_schema)
        ids = [d.next_id("order") for _ in range(20)]
        with lock:
            got.extend(ids)
        d.close()

    threads = [threading.Thread(target=take) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(got) == 80 and len(set(got)) == 80 and min(got) == 1002
    first.close()


def test_data_survives_restart(pg_schema):
    d1 = DB(*pg_schema)
    mandate(d1)
    d1.save_order(order())
    d1.audit.append("ORD-1", "policy", "x")
    d1.close()
    d2 = DB(*pg_schema)  # "server restart"
    assert d2.get_order("ORD-1").state == S.HELD
    assert d2.audit.verify_chain() == (True, None) and len(d2.audit.entries()) == 1
    assert d2.next_id("order") == 1001
    d2.close()


def test_transaction_rolls_back_order_and_audit_together(db):
    mandate(db)
    db.save_order(order())
    with pytest.raises(RuntimeError):
        with db.transaction():
            o = db.get_order("ORD-1")
            o.state = S.CAPTURED
            db.save_order(o)
            db.audit.append("ORD-1", "policy", "state", {"to": "CAPTURED"})
            raise RuntimeError("crash before commit")
    assert db.get_order("ORD-1").state == S.HELD
    assert db.audit.entries("ORD-1") == []


def test_connection_has_timeouts_and_name(db):
    def setting(name: str) -> str:
        return db.conn.execute("SELECT current_setting(%s)", (name,)).fetchone()[0]

    assert setting("statement_timeout") == "15s"
    assert setting("idle_in_transaction_session_timeout") == "30s"
    assert setting("application_name") == "daraji-orchestrator"


def test_db_recovers_after_connection_is_killed(pg_schema):
    url, schema = pg_schema
    d = DB(url, schema)
    mandate(d)
    pid = d.conn.execute("SELECT pg_backend_pid()").fetchone()[0]
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute("SELECT pg_terminate_backend(%s)", (pid,))
    with pytest.raises(psycopg.OperationalError):
        d.get_mandate("MND-1")  # the request that hits the dead connection fails ...
    assert d.get_mandate("MND-1").mandate_id == "MND-1"  # ... the next one reconnects
    d.audit.append(None, "system", "after_reconnect")
    assert d.audit.verify_chain() == (True, None)
    d.close()
