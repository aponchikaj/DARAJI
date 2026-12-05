"""Performance: count network round trips per DB operation through a proxy with a fixed delay.

On hosted Supabase every round trip costs 30-80 ms, so round trips (not query time) decide speed.
Measured before optimizing (20 ms RTT): audit.append ~6, state change + audit ~9.5, audit poll ~3.7.
"""

from __future__ import annotations

import time
from datetime import UTC, date, datetime
from urllib.parse import urlparse

import pytest

from daraji_backend.contracts import CheckoutClaims, CheckoutItem, MandateTerms, OpenMandate, Order
from daraji_backend.contracts import OrderState as S
from daraji_backend.orchestrator.db import DB
from scripts.latency_proxy import start_proxy

RTT_MS = 40.0
NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


@pytest.fixture
def slow_db(pg_schema):
    url, schema = pg_schema
    target = urlparse(url)
    port, stop = start_proxy(target.hostname, target.port or 5432, RTT_MS / 2)
    d = DB(url.replace(f"{target.hostname}:{target.port}", f"127.0.0.1:{port}"), schema)
    d.save_mandate(
        OpenMandate(
            mandate_id="MND-1",
            status="active",
            created_at=NOW,
            terms=MandateTerms(max_amount=300, deadline=date(2026, 12, 11)),
        )
    )
    yield d
    d.close()
    stop()


def _order() -> Order:
    claims = CheckoutClaims(
        checkout_id="CO-1",
        merchant_id="merchant_a",
        reservation_id="R-1",
        total=129.0,
        delivery_by=date(2026, 12, 7),
        items=[CheckoutItem(product_id="A-101", name="x", category="headphones", unit_price=129.0)],
    )
    return Order(
        order_id="ORD-1",
        mandate_id="MND-1",
        state=S.HELD,
        merchant_id="merchant_a",
        checkout_id="CO-1",
        checkout_jwt="jwt",
        checkout=claims,
        total=129.0,
        created_at=NOW,
        updated_at=NOW,
    )


def round_trips(fn, n: int = 6) -> float:
    """Best of n runs, in RTTs: CPU noise from a busy machine only adds time, it never removes a round trip."""
    fn()  # warm up
    best = float("inf")
    for _ in range(n):
        t = time.perf_counter()
        fn()
        best = min(best, (time.perf_counter() - t) * 1000)
    return best / RTT_MS


def test_audit_append_takes_at_most_two_round_trips(slow_db):
    assert round_trips(lambda: slow_db.audit.append("ORD-1", "policy", "x", {"k": "v"})) < 2.6


def test_state_change_with_audit_takes_one_round_trip(slow_db):
    o = _order()
    slow_db.save_order(o)

    def move():
        with slow_db.transaction():
            slow_db.save_order(o)
            slow_db.audit.append("ORD-1", "policy", "state", {"to": "HELD"})

    assert round_trips(move) < 1.6  # was 9.5 before optimization


def test_audit_poll_takes_one_round_trip(slow_db):
    slow_db.audit.append(None, "system", "x")
    assert round_trips(lambda: slow_db.audit.poll(after_seq=1)) < 1.6  # was 3.7 before optimization


def test_poll_returns_the_same_as_verify_plus_entries(slow_db):
    for i in range(3):
        slow_db.audit.append("ORD-1", "policy", "x", {"i": i})
    ok, broken, entries = slow_db.audit.poll("ORD-1", after_seq=1)
    assert (ok, broken) == slow_db.audit.verify_chain(full=True)
    assert entries == slow_db.audit.entries("ORD-1", after_seq=1)


def test_chain_stays_valid_after_pipelined_writes(slow_db):
    o = _order()
    slow_db.save_order(o)
    for i in range(5):
        with slow_db.transaction():
            slow_db.save_order(o)
            slow_db.audit.append("ORD-1", "policy", "state", {"i": i})
    assert slow_db.audit.verify_chain(full=True) == (True, None)
    assert [e["detail"]["i"] for e in slow_db.audit.entries("ORD-1")] == list(range(5))
