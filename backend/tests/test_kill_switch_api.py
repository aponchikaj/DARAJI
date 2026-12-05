"""Human console kill switch: one call stops payments, audited, visible in /api/health."""

from __future__ import annotations


async def test_kill_switch_endpoint_toggles_payments_and_audits(h):
    try:
        r = await h.api.post("/api/admin/payments", json={"enabled": False, "reason": "demo"})
        assert r.status_code == 200 and r.json() == {"payments_enabled": False}
        assert (await h.api.get("/api/health")).json()["payments_enabled"] is False

        r = await h.api.post("/api/admin/payments", json={"enabled": True})
        assert r.json() == {"payments_enabled": True}
        assert (await h.api.get("/api/health")).json()["payments_enabled"] is True

        audit = (await h.api.get("/api/audit", params={"full": "true"})).json()
        actions = [e["action"] for e in audit["entries"]]
        assert "kill_switch_on" in actions and "kill_switch_off" in actions
        assert audit["chain_ok"] is True
    finally:
        h.service.s.PAYMENTS_ENABLED = True  # settings are shared across tests
