"""Operator token (AI-65) on a real stack started with ADMIN_TOKEN set."""

from __future__ import annotations

from tests.e2e.conftest import ADMIN
from tests.e2e.harness import Stack

TOKEN = {"x-admin-token": ADMIN}


def test_admin_routes_need_the_token(admin_stack: Stack):
    st = admin_stack
    assert st.api.get("/api/health").json()["admin_open"] is False
    for path, body in (
        ("/api/admin/payments", {"enabled": False}),
        ("/api/demo/reset", {}),
        ("/api/demo/orders/ORD-1001/deliver", {}),
        ("/api/demo/orders/ORD-1001/fast-forward", {"timer": "auto_capture"}),
    ):
        assert st.api.post(path, json=body).status_code == 401, path
        assert st.api.post(path, json=body, headers={"x-admin-token": "wrong"}).status_code == 401, path
        assert st.api.post(path, json=body, headers={"x-admin-token": ""}).status_code == 401, path
    assert st.api.get("/api/health").json()["payments_enabled"] is True
    failed = [e for e in st.audit()["entries"] if e["action"] == "admin_auth_failed"]
    assert len(failed) == 4  # throttled: one per path per 10 s
    assert all(ADMIN not in str(e["detail"]) and "wrong" not in str(e["detail"]) for e in failed)


def test_kill_switch_with_token(admin_stack: Stack):
    st = admin_stack
    before = st.holds()
    r = st.api.post("/api/admin/payments", json={"enabled": False, "reason": "e2e"}, headers=TOKEN)
    assert r.json() == {"payments_enabled": False}
    try:
        o = st.buy("merchant_a", "A-101").json()
        assert o["state"] == "DENIED" and "K1" in o["decision"]["failed_rules"]
        assert st.holds() == before
    finally:
        r = st.api.post("/api/admin/payments", json={"enabled": True}, headers=TOKEN)
        assert r.json() == {"payments_enabled": True}
    o = st.buy("merchant_a", "A-101").json()
    assert o["state"] == "PAYMENT_CREATED" and st.holds() == before + 1


def test_human_console_and_reads_stay_open(admin_stack: Stack):
    st = admin_stack
    orders = st.api.get("/api/orders").json()
    assert orders, "previous test created orders"
    r = st.api.post(f"/api/orders/{orders[0]['order_id']}/human", json={"action": "release"})
    assert r.status_code != 401
    assert st.api.get("/api/audit/head").status_code == 200
    reset = st.api.post("/api/demo/reset", json={}, headers=TOKEN)
    assert reset.status_code == 200 and st.api.get("/api/orders").json() == []
