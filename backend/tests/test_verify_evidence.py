"""AI-44: GET /api/orders/{id}/verify checks every AP2 link on its own; tampering fails the right check."""

from __future__ import annotations

from daraji_backend.ap2 import mandates
from daraji_backend.ap2.bundle import CHECK_IDS, verify_chain


def check(res: dict, cid: str) -> dict:
    return next(c for c in res["checks"] if c["id"] == cid)


def failed(res: dict) -> list[str]:
    return [c["id"] for c in res["checks"] if not c["ok"]]


async def verify(h, order_id: str) -> dict:
    r = await h.api.get(f"/api/orders/{order_id}/verify")
    assert r.status_code == 200, r.text
    return r.json()


async def test_fresh_t1_order_passes_every_check(h):
    order = await h.held()
    await h.service.demo_deliver(order.order_id)
    res = await h.photo(order.order_id, "ok")
    assert res["order"]["state"] == "CAPTURED"
    v = await verify(h, order.order_id)
    assert v["ok"], [c for c in v["checks"] if not c["ok"]]
    assert [c["id"] for c in v["checks"]] == list(CHECK_IDS)
    assert all(set(c) == {"id", "label_ka", "ok", "detail_ka"} for c in v["checks"])
    assert "129.00" in check(v, "payment_amount")["detail_ka"]
    assert check(v, "payment_mode")["detail_ka"] == "human_not_present"
    # /bundle keeps its shape (T1 equality) and verification is repeatable, writes nothing
    before = len(h.service.audit.entries(order.order_id))
    b = (await h.api.get(f"/api/orders/{order.order_id}/bundle")).json()
    assert set(b) == {"bundle", "verification"} and b["verification"] == {"ok": True, "problems": []}
    assert (await verify(h, order.order_id))["ok"]
    assert len(h.service.audit.entries(order.order_id)) == before


async def test_approved_order_must_be_human_present(h):
    order = await h.buy("A-102")  # over the auto-approve limit -> NEEDS_APPROVAL
    await h.api.post(f"/api/orders/{order.order_id}/approve")
    order = await h.pay(h.service.db.get_order(order.order_id))
    v = await verify(h, order.order_id)
    assert v["ok"], failed(v)
    assert check(v, "payment_mode")["detail_ka"] == "human_present"
    # a human_not_present mandate on an order that needed approval fails the mode check
    b = h.service.evidence_bundle(order.order_id)
    b["payment_mandate"] = mandates.sign_payment_mandate(b["checkout_jwt"], order.total, "GEL", order.merchant_id)
    res = verify_chain(b, {"needed_approval": True})
    assert "payment_mode" in failed(res)
    assert "მოსალოდნელი human_present, ნაპოვნი human_not_present" in check(res, "payment_mode")["detail_ka"]


async def test_tampered_order_total_fails_amount_check(h):
    order = await h.held()
    order.total = 99.0  # someone edits the stored order
    h.service.db.save_order(order)
    v = await verify(h, order.order_id)
    assert not v["ok"]
    c = check(v, "payment_amount")
    assert not c["ok"] and "99.00" in c["detail_ka"] and "129.00" in c["detail_ka"]
    assert check(v, "checkout_sig")["ok"] and check(v, "open_mandate")["ok"]


async def test_swapped_checkout_jwt_fails_hash_link(h):
    order = await h.held()
    b = h.service.evidence_bundle(order.order_id)
    b["checkout_jwt"] = h.checkout("merchant_a", "A-101")  # a genuine, but different, signed checkout
    res = verify_chain(b)
    assert check(res, "checkout_sig")["ok"]  # the new one is validly signed...
    assert not check(res, "checkout_hash")["ok"]  # ...but the closed mandates point at the old one
    assert not check(res, "payment_mandate_sig")["ok"]
    assert "მოსალოდნელი" in check(res, "checkout_hash")["detail_ka"]


async def test_forged_checkout_signature_fails_checkout_sig(h):
    order = await h.held()
    b = h.service.evidence_bundle(order.order_id)
    claims = mandates.jwt.decode(b["checkout_jwt"], options={"verify_signature": False})
    claims.pop("jti", None)
    b["checkout_jwt"] = mandates.sign("merchant_b", claims, ttl_seconds=60)  # merchant_a claims, merchant_b key
    res = verify_chain(b)
    c = check(res, "checkout_sig")
    assert not c["ok"] and "merchant_a" in c["detail_ka"]


async def test_changed_payee_fails_payee_check(h):
    order = await h.held()
    b = h.service.evidence_bundle(order.order_id)
    b["payment_mandate"] = mandates.sign_payment_mandate(b["checkout_jwt"], order.total, "GEL", "merchant_b")
    res = verify_chain(b, {"needed_approval": False})
    assert "payment_payee" in failed(res)
    assert check(res, "payment_payee")["detail_ka"] == "მოსალოდნელი merchant_a, ნაპოვნი merchant_b"
    assert check(res, "payment_amount")["ok"]


async def test_checkout_outside_open_mandate(h):
    order = await h.held()
    b = h.service.evidence_bundle(order.order_id)
    b["open_mandate"] = mandates.sign_open_mandate(
        "MND-X", {"max_amount": 100, "currency": "GEL", "categories": ["accessories"], "deadline": "2020-01-01"}, 600
    )
    res = verify_chain(b)
    assert {"within_max_amount", "within_categories", "within_deadline"} <= set(failed(res))
    assert "ლიმიტი 100.00" in check(res, "within_max_amount")["detail_ka"]
    assert "headphones" not in check(res, "within_categories")["detail_ka"]  # merchant value not echoed


async def test_tbc_extra_and_audit_chain_failures(h):
    order = await h.held()
    b = h.service.evidence_bundle(order.order_id)
    res = verify_chain(b, {"tbc_extra": "AP2 000000000000"})
    assert failed(res) == ["tbc_extra"]
    b["audit"][0]["detail"] = {"tampered": True}
    res = verify_chain(
        b, {"tbc_extra": mandates.extra_field(b["checkout_jwt"]), "chain_ok": False, "chain_broken_at": 7}
    )
    assert failed(res) == ["audit_chain"]
    assert "#7" in check(res, "audit_chain")["detail_ka"]


async def test_receipt_over_authorized_fails(h):
    order = await h.held()
    b = h.service.evidence_bundle(order.order_id)
    ref = mandates.sha256_hex(b["payment_mandate"])
    b["receipts"].append(mandates.sign_receipt(ref, order.pay_id, "Succeeded", 500.0, "completion"))
    res = verify_chain(b, {"tbc_extra": mandates.extra_field(b["checkout_jwt"])})
    assert failed(res) == ["receipts"]
    assert "500.00" in check(res, "receipts")["detail_ka"]


async def test_unknown_order_404(h):
    r = await h.api.get("/api/orders/nope/verify")
    assert r.status_code == 404
