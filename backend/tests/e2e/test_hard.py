"""Adversarial paths on real processes: races, replays, forged callbacks, refused uploads, illegal transitions."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import httpx

from tests.e2e.harness import API, BACKEND, Stack


def test_double_approve_race_creates_one_hold(stack: Stack):
    o = stack.buy("merchant_a", "A-104").json()
    assert o["state"] == "APPROVAL_PENDING"
    before = stack.holds()

    def approve(_):
        with httpx.Client(base_url=API, timeout=20) as c:
            return c.post(f"/api/orders/{o['order_id']}/approve").status_code

    with ThreadPoolExecutor(6) as ex:
        codes = list(ex.map(approve, range(6)))
    assert codes.count(200) >= 1, codes
    assert stack.holds() == before + 1, codes
    assert stack.api.get(f"/api/orders/{o['order_id']}").json()["state"] == "PAYMENT_CREATED"


def test_concurrent_purchases_on_one_mandate_one_payment(stack: Stack):
    mid = stack.mandate()
    before = stack.holds()

    def buy(pid):
        with httpx.Client(base_url=API, timeout=20) as c:
            return c.post("/api/purchase", json={"mandate_id": mid, "merchant_id": "merchant_a", "product_id": pid})

    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(buy, ["A-101", "A-103", "A-201", "A-101"]))
    created = [r.json() for r in res if r.status_code == 200 and r.json().get("state") == "PAYMENT_CREATED"]
    assert len(created) == 1, [r.text[:200] for r in res]  # P10: one active payment per mandate
    assert stack.holds() == before + 1


def test_forged_and_replayed_callbacks(stack: Stack):
    o = stack.buy("merchant_a", "A-101").json()
    oid, pay_id = o["order_id"], o["pay_id"]
    for body in ({"PaymentId": "emu-forged"}, {"PaymentId": pay_id, "Status": "Succeeded"}, [1, 2], "x", {}):
        r = stack.api.post("/payments/tbc/callback", json=body)
        assert r.status_code == 200
    # the body said Succeeded, but TBC (emulator) still says Created: the order must not move
    assert stack.api.get(f"/api/orders/{oid}").json()["state"] == "PAYMENT_CREATED"
    stack.pay(pay_id, order_id=oid, want="HELD")
    for _ in range(3):  # replay after the real callback: idempotent
        stack.api.post("/payments/tbc/callback", json={"PaymentId": pay_id})
    assert stack.api.get(f"/api/orders/{oid}").json()["state"] == "HELD"
    assert stack.audit()["chain_ok"] is True


def test_photo_guards(stack: Stack):
    o = stack.buy("merchant_a", "A-201").json()
    oid = o["order_id"]
    stack.pay(o["pay_id"], order_id=oid, want="HELD")
    jpg = (BACKEND / "demo_assets" / "mock_ok.jpg").read_bytes()
    r = stack.api.post(f"/api/orders/{oid}/photos", files=[("files", ("a.txt", b"hello", "text/plain"))])
    assert r.status_code == 415
    r = stack.api.post(
        f"/api/orders/{oid}/photos", files=[("files", (f"{i}.jpg", jpg, "image/jpeg")) for i in range(7)]
    )
    assert r.status_code == 413
    r = stack.api.post(
        f"/api/orders/{oid}/photos", files=[("files", ("x.jpg", jpg, "image/jpeg"))], data={"complaint": "x" * 1001}
    )
    assert r.status_code == 422
    # not delivered yet: a photo now is a fraud signal -> human review, never a capture
    r = stack.photo(oid, "mock_ok.jpg")
    assert r.status_code == 200 and r.json()["order"]["state"] != "CAPTURED", r.text[:300]
    # duplicate photo on another order (same SHA-256) must not be accepted as fresh evidence either
    o2 = stack.buy("merchant_a", "A-101").json()
    stack.pay(o2["pay_id"], order_id=o2["order_id"], want="HELD")
    stack.api.post(f"/api/demo/orders/{o2['order_id']}/deliver", json={})
    r2 = stack.photo(o2["order_id"], "mock_ok.jpg")
    assert r2.json()["order"]["state"] == "HUMAN_REVIEW", r2.text[:300]


def test_illegal_transitions_refused(stack: Stack):
    o = stack.buy("merchant_a", "A-103").json()
    oid = o["order_id"]
    assert stack.api.post(f"/api/orders/{oid}/offer", json={"accept": True}).status_code in (400, 409)
    assert stack.api.post(f"/api/orders/{oid}/confirm-ok").status_code in (400, 409)
    assert stack.api.post(f"/api/orders/{oid}/human", json={"action": "capture_full"}).status_code in (400, 409)
    assert stack.api.post(f"/api/demo/orders/{oid}/fast-forward", json={"timer": "nope"}).status_code in (400, 409, 422)
    assert stack.api.post(f"/api/orders/{oid}/approve").status_code in (400, 409)
    assert stack.api.get(f"/api/orders/{oid}").json()["state"] == "PAYMENT_CREATED"
    stack.pay(o["pay_id"], order_id=oid, want="HELD")
    ff = stack.api.post(f"/api/demo/orders/{oid}/fast-forward", json={"timer": "hold_expiry"}).json()
    assert ff["state"] == "RELEASED"
    # a released order cannot be captured afterwards by the human console
    r = stack.api.post(f"/api/orders/{oid}/human", json={"action": "capture_full"})
    assert r.status_code in (400, 409) and stack.api.get(f"/api/orders/{oid}").json()["state"] == "RELEASED"


def test_mandate_tampering(stack: Stack):
    deadline = "2099-01-01"
    assert stack.api.post("/api/mandates", json={"max_amount": -5, "deadline": deadline}).status_code == 422
    assert stack.api.post("/api/mandates/MND-NOPE/confirm", json={}).status_code == 404
    mid = stack.api.post("/api/mandates", json={"max_amount": 100, "deadline": "2026-12-20"}).json()["mandate_id"]
    # unsigned (draft) mandate cannot buy
    r = stack.api.post("/api/purchase", json={"mandate_id": mid, "merchant_id": "merchant_a", "product_id": "A-101"})
    assert r.status_code in (400, 409) or r.json().get("state") == "DENIED"
    stack.api.post(f"/api/mandates/{mid}/confirm", json={})
    # P1: 129 > 100
    r = stack.api.post("/api/purchase", json={"mandate_id": mid, "merchant_id": "merchant_a", "product_id": "A-101"})
    assert r.json()["state"] == "DENIED" and "P1" in r.json()["decision"]["failed_rules"]
    # unknown merchant
    r = stack.api.post("/api/purchase", json={"mandate_id": mid, "merchant_id": "merchant_z", "product_id": "A-101"})
    assert r.status_code == 409
