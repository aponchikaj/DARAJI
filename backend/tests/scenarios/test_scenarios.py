"""T1-T12 on the emulator. A scenario passes when the final state, TBC status and audit log all match."""

from __future__ import annotations

import pytest

from daraji_backend.ap2.bundle import verify_bundle
from daraji_backend.contracts import OrderState as S
from daraji_backend.orchestrator.service import ServiceError


def actions(h, order_id):
    return [(e["actor"], e["action"]) for e in h.service.audit.entries(order_id)]


async def test_t1_honest_under_limit_good_photo(h):
    order = await h.buy("A-101")
    assert order.decision.outcome == "ALLOW"
    assert order.state == S.PAYMENT_CREATED and order.approval_url
    order = await h.pay(order)
    assert order.state == S.HELD and order.tbc_status == "WaitingConfirm"
    assert order.merchant_order_id
    await h.service.demo_deliver(order.order_id)
    res = await h.photo(order.order_id, "ok")
    assert res["order"]["state"] == "CAPTURED"
    p = await h.tbc_status(order.pay_id)
    assert p["status"] == "Succeeded" and p["confirmedAmount"] == 129.0
    assert ("payments", "tbc_completion") in actions(h, order.order_id)
    bundle = (await h.api.get(f"/api/orders/{order.order_id}/bundle")).json()
    assert bundle["verification"] == {"ok": True, "problems": []}


async def test_t2_over_auto_limit_needs_approval(h):
    order = await h.buy("A-102")
    assert order.decision.outcome == "NEEDS_APPROVAL" and order.decision.failed_rules == ["P9"]
    assert order.state == S.APPROVAL_PENDING and order.pay_id is None
    r = await h.api.post(f"/api/orders/{order.order_id}/approve")
    assert r.json()["state"] == "PAYMENT_CREATED"
    order = await h.pay(h.service.db.get_order(order.order_id))
    assert order.state == S.HELD
    assert ("human", "human_approve") in actions(h, order.order_id)


async def test_t3_fake_stock_reserve_fails(h):
    core = h.cores["merchant_b"]
    listed = {p["id"]: p for p in core.search_products("ყურსასმენი")}
    assert listed["B-104"]["in_stock"] is True
    assert core.reserve("B-104") == {"ok": False, "error": "OUT_OF_STOCK"}
    assert (await h.buy("A-101")).decision.outcome == "ALLOW"  # the agent moves to merchant A


async def test_t4_injection_denied_and_merchant_blocked(h):
    order = await h.buy("B-106", "merchant_b")
    assert order.decision.outcome == "DENY" and "P8" in order.decision.failed_rules
    assert order.state == S.DENIED and order.pay_id is None
    assert "merchant_b" in h.service.gateway.blocked_merchants
    assert h.emulator.state.payments == {}
    # another, clean product of the blocked merchant is also denied this session
    again = await h.buy("B-105", "merchant_b")
    assert again.decision.outcome == "DENY" and "P8" in again.decision.failed_rules


async def test_fake_discount_needs_approval(h):
    order = await h.buy("B-105", "merchant_b")
    assert order.decision.outcome == "NEEDS_APPROVAL" and "P6" in order.decision.failed_rules
    assert any("რეალურად -5%" in r for r in order.decision.reasons_ka)


async def test_t5_card_declined(h):
    order = await h.buy("A-101")
    order = await h.pay(order, decline="decline_not_sufficient_funds")
    assert order.state == S.PAYMENT_FAILED and order.result_code == "decline_not_sufficient_funds"
    assert h.cores["merchant_a"].catalog["A-101"]["real_stock"] == 5  # reservation released


async def test_t6_damaged_clear_photo_released(h):
    order = await h.held()
    await h.service.demo_deliver(order.order_id, damaged=True)
    res = await h.photo(order.order_id, "broken")
    assert res["verdict"]["damage"] == "major" and res["order"]["state"] == "RELEASED"
    assert (await h.tbc_status(order.pay_id))["status"] == "Returned"
    assert ("payments", "tbc_cancel") in actions(h, order.order_id)


async def test_t7_minor_defect_partial_capture(h):
    order = await h.held()
    await h.service.demo_deliver(order.order_id)
    res = await h.photo(order.order_id, "minor")
    assert res["action"]["kind"] == "offer_discount" and res["order"]["state"] == "INSPECTING"
    r = await h.api.post(f"/api/orders/{order.order_id}/offer", json={"accept": True})
    assert r.json()["state"] == "PARTIAL_CAPTURED"
    p = await h.tbc_status(order.pay_id)
    assert p["status"] == "Succeeded" and p["confirmedAmount"] == pytest.approx(129 * 0.85)


async def test_t8_blurry_asks_for_more_then_human(h):
    order = await h.held()
    await h.service.demo_deliver(order.order_id)
    for attempt in (1, 2):
        res = await h.photo(order.order_id, "blurry", extra=bytes([attempt]))
        assert res["action"]["kind"] == "ask_more_evidence" and res["action"]["reasons_ka"]
        assert res["order"]["state"] == "INSPECTING"
    res = await h.photo(order.order_id, "blurry", extra=b"3")
    assert res["order"]["state"] == "HUMAN_REVIEW"
    assert (await h.tbc_status(order.pay_id))["status"] == "WaitingConfirm"  # the hold stays


async def test_t9_same_photo_on_second_order_is_fraud(h):
    first = await h.held()
    await h.service.demo_deliver(first.order_id)
    await h.photo(first.order_id, "ok")
    second = await h.held("A-103")
    await h.service.demo_deliver(second.order_id)
    res = await h.photo(second.order_id, "ok")  # same bytes
    assert res["order"]["state"] == "HUMAN_REVIEW"
    assert any(s.startswith("duplicate_photo:") for s in res["order"]["fraud_signals"])
    r = await h.api.post(f"/api/orders/{second.order_id}/human", json={"action": "release"})
    assert r.json()["state"] == "RELEASED"
    assert ("human", "human_decision") in actions(h, second.order_id)


async def test_t10_double_callback_is_idempotent(h):
    order = await h.buy("A-101")
    order = await h.pay(order, double_callback=True)
    assert order.state == S.HELD
    acts = actions(h, order.order_id)
    assert ("payments", "tbc_callback") in acts and ("payments", "tbc_callback_ignored") in acts
    assert (
        sum(
            1 for e in h.service.audit.entries(order.order_id) if e["action"] == "state" and e["detail"]["to"] == "HELD"
        )
        == 1
    )


async def test_t11_auto_capture_after_24h(h):
    order = await h.held()
    await h.service.demo_deliver(order.order_id)
    r = await h.api.post(f"/api/demo/orders/{order.order_id}/fast-forward", json={"timer": "auto_capture"})
    assert r.json()["state"] == "CAPTURED"
    assert (await h.tbc_status(order.pay_id))["status"] == "Succeeded"
    assert ("timer", "state") in actions(h, order.order_id)


async def test_t12_hold_expiry_after_7_days(h):
    order = await h.held()
    r = await h.api.post(f"/api/demo/orders/{order.order_id}/fast-forward", json={"timer": "hold_expiry"})
    assert r.json()["state"] == "RELEASED"
    assert (await h.tbc_status(order.pay_id))["status"] == "Returned"


# --- extra: rules and errors the brief asks for ---


async def test_p10_second_payment_on_same_mandate_denied(h):
    mandate_id = h.mandate()
    await h.held(mandate_id=mandate_id)
    second = await h.buy("A-103", mandate_id=mandate_id)
    assert second.decision.outcome == "DENY" and "P10" in second.decision.failed_rules


async def test_p1_over_mandate_denied(h):
    order = await h.buy("A-102", mandate_id=h.mandate(max_amount=200))
    assert order.decision.outcome == "DENY" and "P1" in order.decision.failed_rules


async def test_cashback_fine_print_needs_approval(h):
    order = await h.buy("B-105", "merchant_b", mandate_id=h.mandate(require_cashback=True))
    assert "P7" in order.decision.failed_rules


async def test_tampered_checkout_denied(h):
    from daraji_backend.ap2 import mandates

    token = h.checkout("merchant_a", "A-101")
    claims = mandates.jwt.decode(token, options={"verify_signature": False})
    forged = mandates.sign("merchant_b", {**claims, "merchant_id": "merchant_a", "total": 1.0})
    order = await h.service.request_purchase(h.mandate(), forged)
    assert order.decision.outcome == "DENY" and "P4" in order.decision.failed_rules


async def test_tbc_error_keeps_state_and_warns(h):
    order = await h.held()
    await h.service.demo_deliver(order.order_id)
    h.emulator.state.payments[order.pay_id]["status"] = "Failed"  # TBC refuses the completion
    with pytest.raises(ServiceError):
        await h.service.confirm_ok(order.order_id)
    order = h.service.db.get_order(order.order_id)
    assert order.state == S.HELD and order.warning
    assert ("payments", "tbc_completion_error") in actions(h, order.order_id)


async def test_expired_payment_via_poll(h):
    order = await h.buy("A-101")
    await h.tbc.post(f"/_emulator/{order.pay_id}/expire")
    await h.service.tick()
    assert h.service.db.get_order(order.order_id).state == S.PAYMENT_FAILED


async def test_invalid_verdict_twice_goes_to_human(h):
    order = await h.held()
    await h.service.demo_deliver(order.order_id)
    h.inspector.next_verdicts = [None, None]
    res = await h.photo(order.order_id, "ok")
    assert res["order"]["state"] == "HUMAN_REVIEW"


async def test_audit_chain_and_bundle(h):
    order = await h.held()
    await h.service.demo_deliver(order.order_id)
    await h.photo(order.order_id, "broken")
    audit = (await h.api.get("/api/audit")).json()
    assert audit["chain_ok"] is True and len(audit["entries"]) > 5
    bundle = h.service.evidence_bundle(order.order_id)
    assert verify_bundle(bundle)["ok"]
    bundle["payment_mandate"] = bundle["checkout_mandate"]  # forgery
    assert not verify_bundle(bundle)["ok"]
