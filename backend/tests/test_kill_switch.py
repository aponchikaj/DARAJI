"""AI-40: kill switch (K1) and spend velocity caps (V1). KILL-01, VEL-01; plus AP2 mandate mode per path."""

from __future__ import annotations

from datetime import date, timedelta

import jwt
import pytest

from daraji_backend.contracts import CheckoutClaims, CheckoutItem, MandateTerms
from daraji_backend.contracts import OrderState as S
from daraji_backend.orchestrator.service import ServiceError
from daraji_backend.policy import rules


def actions(h, order_id):
    return [e["action"] for e in h.service.audit.entries(order_id)]


# --- pure rules --------------------------------------------------------------------

TERMS = MandateTerms(max_amount=300, deadline=date.today() + timedelta(days=5))
CHECKOUT = CheckoutClaims(
    checkout_id="CO-1",
    merchant_id="merchant_a",
    reservation_id="R-1",
    total=129.0,
    delivery_by=date.today() + timedelta(days=2),
    items=[CheckoutItem(product_id="A-101", name="x", category="headphones", unit_price=129.0, old_price=None)],
)


def _ev(**kw):
    base = dict(signature_ok=True, reservation_active=True, today=date.today())
    return rules.Evidence(**{**base, **kw})


def test_k1_rule_denies_when_payments_disabled():
    d = rules.evaluate_purchase(TERMS, CHECKOUT, _ev(payments_enabled=False))
    assert d.outcome == "DENY" and d.failed_rules == ["K1"]
    assert d.reasons_ka == ["გადახდები დროებით შეჩერებულია (kill switch)"]
    assert [r.code for r in d.rules][0] == "K1"


@pytest.mark.parametrize(
    "kw,ok",
    [
        ({}, True),  # no caps given: rule passes (existing callers)
        ({"max_spend_per_hour": 1000, "spent_last_hour": 871}, True),  # 871 + 129 == 1000: still allowed
        ({"max_spend_per_hour": 1000, "spent_last_hour": 872}, False),
        ({"max_spend_per_day": 3000, "spent_last_day": 2900}, False),
        ({"max_spend_per_hour": 1000, "max_spend_per_day": 3000, "spent_last_day": 100}, True),
    ],
)
def test_v1_rule(kw, ok):
    d = rules.evaluate_purchase(TERMS, CHECKOUT, _ev(**kw))
    assert ("V1" not in d.failed_rules) is ok
    if not ok:
        assert d.outcome == "DENY" and "ლიმიტ" in d.reasons_ka[0]


# --- KILL-01 (harness, local Postgres) ---------------------------------------------


async def test_kill01_kill_switch_denies_and_audits(h):
    h.service.s.PAYMENTS_ENABLED = False
    order = await h.buy("A-101")
    assert order.decision.outcome == "DENY" and "K1" in order.decision.failed_rules
    assert any(r.code == "K1" and not r.ok for r in order.decision.rules)
    assert order.state == S.DENIED and order.pay_id is None
    assert h.emulator.state.payments == {}
    acts = actions(h, order.order_id)
    assert "kill_switch" in acts and "rule_failed" in acts
    # switching it back on lets the next purchase through
    h.service.s.PAYMENTS_ENABLED = True
    assert (await h.buy("A-103")).state == S.PAYMENT_CREATED


async def test_kill01_create_hold_checks_again(h):
    """Approved while on, switched off before the hold: no TBC call, order denied, audited."""
    order = await h.buy("A-102")  # 249 > auto limit -> NEEDS_APPROVAL
    assert order.state == S.APPROVAL_PENDING
    h.service.s.PAYMENTS_ENABLED = False
    with pytest.raises(ServiceError):
        await h.service.human_approve(order.order_id)
    order = h.service.db.get_order(order.order_id)
    assert order.state == S.DENIED and order.pay_id is None
    assert h.emulator.state.payments == {}
    assert "kill_switch" in actions(h, order.order_id)


# --- VEL-01: many mandates cannot drain the card -----------------------------------


async def test_vel01_velocity_cap_across_mandates(h):
    h.service.s.MAX_SPEND_PER_HOUR = 300.0
    first = await h.buy("A-101")  # 129, mandate 1
    assert first.state == S.PAYMENT_CREATED
    second = await h.buy("A-103")  # 89, mandate 2: 218 <= 300
    assert second.state == S.PAYMENT_CREATED
    third = await h.buy("A-101")  # 129, mandate 3: 347 > 300
    assert third.decision.outcome == "DENY" and third.decision.failed_rules == ["V1"]
    assert third.state == S.DENIED and third.pay_id is None
    decision = [e for e in h.service.audit.entries(third.order_id) if e["action"] == "decision"][-1]
    assert decision["detail"]["spent_last_hour"] == 218.0
    assert any(
        e["action"] == "rule_failed" and e["detail"]["rule"] == "V1" for e in h.service.audit.entries(third.order_id)
    )


async def test_vel01_daily_cap(h):
    h.service.s.MAX_SPEND_PER_DAY = 200.0
    assert (await h.buy("A-101")).state == S.PAYMENT_CREATED
    assert "V1" in (await h.buy("A-103")).decision.failed_rules  # 129 + 89 > 200


# --- AP2: payment mandate mode follows the path, and is consumed once --------------


def _mode(order) -> str:
    return jwt.decode(order.payment_mandate_jwt, options={"verify_signature": False})["mode"]


async def test_allow_path_is_human_not_present(h):
    order = await h.buy("A-101")
    assert order.decision.outcome == "ALLOW"
    assert _mode(h.service.db.get_order(order.order_id)) == "human_not_present"
    hold = [e for e in h.service.audit.entries(order.order_id) if e["action"] == "tbc_create"][-1]
    assert hold["detail"]["mandate_mode"] == "human_not_present"


async def test_approved_path_is_human_present(h):
    order = await h.buy("A-102")
    assert order.decision.outcome == "NEEDS_APPROVAL"
    order = await h.service.human_approve(order.order_id)
    assert order.state == S.PAYMENT_CREATED
    assert _mode(h.service.db.get_order(order.order_id)) == "human_present"


async def test_payment_mandate_is_consumed(h):
    from daraji_backend.ap2 import mandates

    order = await h.buy("A-101")
    with pytest.raises(mandates.ReplayError):
        mandates.consume_payment_mandate(h.service.db.get_order(order.order_id).payment_mandate_jwt)
