"""Money races: one payment per signed checkout, P10, and V1 spend caps under concurrent purchase/approval."""

from __future__ import annotations

import asyncio
import random

from daraji_backend.contracts import OrderState as S
from daraji_backend.orchestrator.service import SPEND_STATES, ServiceError
from tests.stress._helpers import assert_chain, mandate

N = 20


def _only_service_errors(results: list) -> list:
    unexpected = [r for r in results if isinstance(r, BaseException) and not isinstance(r, ServiceError)]
    assert not unexpected, unexpected
    return [r for r in results if not isinstance(r, BaseException)]


async def test_20_concurrent_purchases_of_one_checkout_on_one_mandate(h):
    mid = h.mandate()
    jwt = h.checkout("merchant_a", "A-101")
    results = await asyncio.gather(*(h.service.request_purchase(mid, jwt) for _ in range(N)), return_exceptions=True)
    orders = _only_service_errors(results)
    assert len(orders) == 1 and orders[0].state == S.PAYMENT_CREATED, orders
    assert sum(isinstance(r, ServiceError) for r in results) == N - 1
    stored = h.service.db.list_orders(mandate_id=mid)
    assert [o.state for o in stored] == [S.PAYMENT_CREATED]
    assert len(h.emulator.state.payments) == 1
    rows = assert_chain(h)
    assert sum(r["action"] == "checkout_replay" for r in rows) == N - 1


async def test_one_checkout_replayed_across_20_mandates_backs_one_payment(h):
    jwt = h.checkout("merchant_a", "A-101")
    mandates = [h.mandate() for _ in range(N)]
    random.Random(7).shuffle(mandates)
    results = await asyncio.gather(*(h.service.request_purchase(m, jwt) for m in mandates), return_exceptions=True)
    orders = _only_service_errors(results)
    assert len(orders) == 1 and orders[0].state == S.PAYMENT_CREATED
    active = [o for o in h.service.db.list_orders() if o.state in SPEND_STATES]
    assert len(active) == 1 and len(h.emulator.state.payments) == 1
    # the hold completes; the checkout still cannot be bought again
    await h.pay(orders[0])
    again = await asyncio.gather(*(h.service.request_purchase(m, jwt) for m in mandates[:5]), return_exceptions=True)
    assert all(isinstance(r, ServiceError) for r in again)
    assert len(h.emulator.state.payments) == 1
    assert_chain(h)


async def test_many_checkouts_on_one_mandate_keep_p10(h):
    """Different checkouts racing on the same mandate: at most one active payment (P10 / one active checkout)."""
    mid = h.mandate()
    jwts = [h.checkout("merchant_a", "A-201") for _ in range(10)]
    results = await asyncio.gather(*(h.service.request_purchase(mid, j) for j in jwts), return_exceptions=True)
    _only_service_errors(results)
    stored = h.service.db.list_orders(mandate_id=mid)
    assert sum(o.state in SPEND_STATES for o in stored) == 1, [o.state for o in stored]
    assert sum(o.state in (S.CHECKOUT_READY, S.APPROVAL_PENDING) for o in stored) == 0
    assert len(h.emulator.state.payments) == 1
    assert_chain(h)


def _held_total(h) -> float:
    return round(sum(o.total for o in h.service.db.list_orders() if o.state in SPEND_STATES), 2)


async def test_v1_hourly_cap_holds_under_concurrent_purchases_on_many_mandates(h):
    h.service.s.MAX_SPEND_PER_HOUR = 100.0  # A-201 costs 25: exactly four fit
    pairs = [(mandate(h), h.checkout("merchant_a", "A-201")) for _ in range(12)]
    results = await asyncio.gather(*(h.service.request_purchase(m, j) for m, j in pairs), return_exceptions=True)
    orders = _only_service_errors(results)
    created = [o for o in orders if o.state == S.PAYMENT_CREATED]
    denied = [o for o in orders if o.state == S.DENIED]
    assert len(created) == 4 and len(denied) == 8, [o.state for o in orders]
    assert all("V1" in o.decision.failed_rules for o in denied)
    assert _held_total(h) <= 100.0 and len(h.emulator.state.payments) == 4
    # denied orders gave their reservations back
    assert h.cores["merchant_a"].catalog["A-201"]["real_stock"] == 20 - 4
    assert_chain(h)


async def test_concurrent_human_approvals_never_exceed_the_cap(h):
    h.service.s.MAX_SPEND_PER_HOUR = 100.0
    pending = []
    for _ in range(8):  # auto_approve_limit below the price: P9 parks every order in APPROVAL_PENDING
        order = await h.service.request_purchase(mandate(h, auto_approve_limit=10), h.checkout("merchant_a", "A-201"))
        assert order.state == S.APPROVAL_PENDING, order.decision
        pending.append(order.order_id)
    # direct purchases on other mandates race the approvals for the same hourly budget
    direct = [(mandate(h), h.checkout("merchant_a", "A-202")) for _ in range(4)]
    tasks = [h.service.human_approve(oid) for oid in pending]
    tasks += [h.service.request_purchase(m, j) for m, j in direct]
    tasks += [h.service.human_approve(oid) for oid in pending[:4]]  # double clicks
    random.Random(3).shuffle(tasks)
    results = await asyncio.gather(*tasks, return_exceptions=True)
    _only_service_errors(results)
    held = _held_total(h)
    assert held <= 100.0, held
    assert held >= 100.0 - 25.0  # the cap was actually used, not refused across the board
    payments = h.emulator.state.payments
    assert len(payments) == sum(o.state in SPEND_STATES for o in h.service.db.list_orders())
    assert round(sum(p["amount"] for p in payments.values()), 2) == held
    for oid in pending:  # every approval ended in a legal state, none stuck
        assert h.service.db.get_order(oid).state in (S.PAYMENT_CREATED, S.DENIED)
    assert_chain(h)
