"""AI-65: kill switch and demo buttons need X-Admin-Token when ADMIN_TOKEN is set; empty token = open."""

from __future__ import annotations

import httpx
import pytest

from daraji_backend.orchestrator.app import create_app

TOKEN = "s3cret-token"
PROTECTED = [
    ("/api/admin/payments", {"enabled": True}),
    ("/api/demo/orders/ORD-9999/deliver", {"damaged": False}),
    ("/api/demo/orders/ORD-9999/fast-forward", {"timer": "auto_capture"}),
    ("/api/demo/reset", None),
]


@pytest.fixture
def token(h):
    h.service.s.ADMIN_TOKEN = TOKEN
    yield TOKEN
    h.service.s.ADMIN_TOKEN = ""


async def failed_entries(h) -> list[dict]:
    entries = (await h.api.get("/api/audit")).json()["entries"]
    return [e for e in entries if e["action"] == "admin_auth_failed"]


async def test_open_when_token_is_empty(h):
    r = await h.api.post("/api/admin/payments", json={"enabled": True})
    assert r.status_code == 200
    assert (await h.api.get("/api/health")).json()["admin_open"] is True
    assert await failed_entries(h) == []


@pytest.mark.parametrize(("path", "body"), PROTECTED)
async def test_missing_or_wrong_token_is_401_and_audited(h, token, path, body):
    for headers in ({}, {"X-Admin-Token": "nope"}, {"X-Admin-Token": "s3cret-token-"}):
        r = await h.api.post(path, json=body, headers=headers)
        assert r.status_code == 401, (path, headers)
        assert r.json()["detail"] == "ადმინისტრატორის ტოკენი არასწორია"
    failed = await failed_entries(h)
    assert len(failed) == 1  # three failures in 10 s on one path -> one entry
    assert failed[0]["actor"] == "orchestrator"
    assert failed[0]["detail"] == {"path": path}
    assert TOKEN not in str(failed[0]) and "nope" not in str(failed[0])


async def test_non_ascii_token_header_is_401_not_500(h, token):
    r = await h.api.post("/api/admin/payments", json={"enabled": True}, headers={"X-Admin-Token": "სიტყვა".encode()})
    assert r.status_code == 401


async def test_right_token_passes_and_health_is_closed(h, token):
    r = await h.api.post("/api/admin/payments", json={"enabled": True}, headers={"X-Admin-Token": token})
    assert r.status_code == 200
    r = await h.api.post(
        "/api/demo/orders/ORD-9999/fast-forward", json={"timer": "auto_capture"}, headers={"X-Admin-Token": token}
    )
    assert r.status_code not in (401, 403)  # passes the gate; the unknown order is the service's business
    assert (await h.api.get("/api/health")).json()["admin_open"] is False
    assert await failed_entries(h) == []


async def test_read_routes_and_human_console_stay_open(h, token):
    assert (await h.api.get("/api/orders")).status_code == 200
    assert (await h.api.get("/api/audit")).status_code == 200
    assert (await h.api.get("/api/health")).status_code == 200
    r = await h.api.post("/api/orders/ORD-9999/human", json={"action": "release"})
    assert r.status_code != 401  # human oversight path is intentionally not gated


async def test_failure_audit_is_rate_limited_per_path_per_10s(h, token):
    now = [1000.0]
    app = create_app(h.service, None, run_background=False, clock=lambda: now[0])
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        for _ in range(25):
            await c.post("/api/admin/payments", json={"enabled": True}, headers={"X-Admin-Token": "x"})
        assert len(await failed_entries(h)) == 1
        await c.post("/api/demo/reset", headers={"X-Admin-Token": "x"})  # other path: own entry
        assert len(await failed_entries(h)) == 2
        now[0] += 9.9
        await c.post("/api/admin/payments", json={"enabled": True})
        assert len(await failed_entries(h)) == 2
        now[0] += 0.2
        await c.post("/api/admin/payments", json={"enabled": True})
        assert len(await failed_entries(h)) == 3
