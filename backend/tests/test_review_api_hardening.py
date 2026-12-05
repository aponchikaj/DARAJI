"""Review fixes for the HTTP API: rate-limit bookkeeping, callback body shapes, upload and query bounds,
SSE stream cap, background task shutdown."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace as NS

import httpx
import pytest

from daraji_backend.agent.events import EventHub
from daraji_backend.orchestrator import app as app_module
from daraji_backend.orchestrator.app import SlidingWindow, create_app


def client(app, ip: str = "10.0.0.1") -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=(ip, 1234)), base_url="http://t")


async def send(c: httpx.AsyncClient, sid: str) -> int:
    return (await c.post("/api/chat", json={"session_id": sid, "message": "hi"})).status_code


# --- rate limiter ---------------------------------------------------------------------


def test_check_records_nothing_and_creates_no_key():
    w = SlidingWindow(1, 60, clock=lambda: 0.0)
    assert w.check("a") is None
    assert len(w) == 0
    assert w.hit("a") is None
    assert w.check("a") is not None
    assert w.hit("a") is not None


async def test_ip_refusal_does_not_spend_the_session_quota(h):
    h.service.s.CHAT_RATE_PER_SESSION, h.service.s.CHAT_RATE_PER_IP = 1, 1
    try:
        app = create_app(h.service, None, run_background=False, clock=lambda: 1000.0)
        x, y = client(app, "10.0.0.1"), client(app, "10.0.0.2")
        assert await send(x, "sA") == 503  # allowed (Shopper off in the harness)
        assert await send(x, "sB") == 429  # refused by the IP window
        assert await send(y, "sB") == 503  # sB never got a request through: its slot is still free
    finally:
        h.service.s.CHAT_RATE_PER_SESSION, h.service.s.CHAT_RATE_PER_IP = 10, 30


async def test_one_ip_cycling_session_ids_does_not_grow_the_session_map(h):
    h.service.s.CHAT_RATE_PER_SESSION, h.service.s.CHAT_RATE_PER_IP = 10, 2
    try:
        app = create_app(h.service, None, run_background=False, clock=lambda: 1000.0)
        c = client(app)
        codes = [await send(c, f"s{i}") for i in range(50)]
        assert codes.count(503) == 2 and codes.count(429) == 48
        assert len(app.state.rate_windows["session"]) == 2  # refused requests left no key behind
        assert await send(client(app, "10.0.0.9"), "s5") == 503  # and used no session slot
    finally:
        h.service.s.CHAT_RATE_PER_SESSION, h.service.s.CHAT_RATE_PER_IP = 10, 30


# --- TBC callback body shapes ---------------------------------------------------------


@pytest.mark.parametrize("body", [[1, 2], "x", 5, None, {"PaymentId": 123}, {"PaymentId": {"a": 1}}])
async def test_callback_with_odd_json_is_200_and_not_processed(h, body):
    r = await h.api.post("/payments/tbc/callback", json=body)
    assert r.status_code == 200
    entries = (await h.api.get("/api/audit")).json()["entries"]
    assert not [e for e in entries if e["action"] == "tbc_callback_error"]


# --- uploads and query bounds ------------------------------------------------------------


async def test_complaint_longer_than_the_cap_is_422(h):
    files = [("files", ("p.jpg", b"\xff\xd8\xff", "image/jpeg"))]
    long = "x" * (app_module.MAX_COMPLAINT_CHARS + 1)
    r = await h.api.post("/api/orders/o-1/photos", files=files, data={"complaint": long})
    assert r.status_code == 422


async def test_oversized_photo_body_is_413_before_parsing(h, monkeypatch):
    monkeypatch.setattr(app_module, "MAX_PHOTO_REQUEST_BYTES", 1000)
    files = [("files", ("p.jpg", b"\xff\xd8\xff" + b"0" * 5000, "image/jpeg"))]
    r = await h.api.post("/api/orders/o-1/photos", files=files)
    assert r.status_code == 413
    assert r.json()["detail"]


@pytest.mark.parametrize(
    "params", [{"query": "q" * 201}, {"max_price": "-1"}, {"max_price": "nan"}, {"max_price": "inf"}]
)
async def test_compare_rejects_unbounded_input(h, params):
    r = await h.api.get("/api/products/compare", params=params)
    assert r.status_code == 422


# --- SSE ---------------------------------------------------------------------------------


async def test_sse_streams_per_session_are_capped(h):
    hub = EventHub()
    for _ in range(app_module.MAX_SSE_PER_SESSION):
        hub._ch("s1").queues.add(asyncio.Queue())
    app = create_app(h.service, NS(event_hub=hub), run_background=False)
    async with client(app) as c:
        r = await asyncio.wait_for(c.get("/api/chat/s1/events"), 5)
    assert r.status_code == 429
    assert r.headers["retry-after"]


# --- background ticker ---------------------------------------------------------------------


async def test_lifespan_exit_waits_for_the_ticker(h):
    h.service.s.TBC_POLL_INTERVAL_SECONDS = 3600
    app = create_app(h.service, None, run_background=True)
    async with app.router.lifespan_context(app):
        await asyncio.sleep(0)
        tickers = [t for t in asyncio.all_tasks() if t.get_coro().__name__ == "ticker"]
        assert tickers
    assert all(t.done() for t in tickers)
