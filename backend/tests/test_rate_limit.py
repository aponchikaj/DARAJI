"""AI-66: POST /api/chat is limited per session and per client address (429 + Retry-After).

The harness runs with shopper=None, so an allowed request ends in 503 (Shopper off) and a refused one in 429.
"""

from __future__ import annotations

import httpx
import pytest

from daraji_backend.orchestrator.app import SlidingWindow, create_app

# --- the window itself (no DB) ---


def test_window_allows_limit_then_blocks_then_recovers():
    now = [0.0]
    w = SlidingWindow(3, 60, clock=lambda: now[0])
    assert [w.hit("a") for _ in range(3)] == [None, None, None]
    wait = w.hit("a")
    assert wait is not None and 59 <= wait <= 60
    assert w.hit("b") is None  # other keys unaffected
    now[0] = 61
    assert w.hit("a") is None


def test_refused_hits_do_not_extend_the_window():
    now = [0.0]
    w = SlidingWindow(1, 60, clock=lambda: now[0])
    assert w.hit("a") is None
    for t in (10, 20, 30):
        now[0] = t
        assert w.hit("a") is not None
    now[0] = 60
    assert w.hit("a") is None


def test_zero_limit_disables():
    w = SlidingWindow(0, 60)
    assert all(w.hit("a") is None for _ in range(100))
    assert len(w) == 0


def test_prune_drops_idle_keys():
    now = [0.0]
    w = SlidingWindow(2, 60, clock=lambda: now[0])
    for i in range(50):
        w.hit(f"k{i}")
    now[0] = 120
    w.prune()
    assert len(w) == 0


def test_key_map_stays_bounded():
    now = [0.0]
    w = SlidingWindow(1, 60, clock=lambda: now[0])
    for i in range(2000):
        now[0] = i * 0.1  # keys go idle after 60 s and are pruned on the way
        w.hit(f"k{i}")
    assert len(w) <= 700


# --- the route ---


@pytest.fixture
def clock():
    return [1000.0]


@pytest.fixture
def make_client(h, clock):
    clients = []

    def make(per_session: int = 10, per_ip: int = 30) -> httpx.AsyncClient:
        h.service.s.CHAT_RATE_PER_SESSION, h.service.s.CHAT_RATE_PER_IP = per_session, per_ip
        app = create_app(h.service, None, run_background=False, clock=lambda: clock[0])
        c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
        clients.append(c)
        return c

    yield make
    h.service.s.CHAT_RATE_PER_SESSION, h.service.s.CHAT_RATE_PER_IP = 10, 30


async def send(client: httpx.AsyncClient, sid: str) -> httpx.Response:
    return await client.post("/api/chat", json={"session_id": sid, "message": "hi"})


async def limited_entries(h) -> list[dict]:
    entries = (await h.api.get("/api/audit")).json()["entries"]
    return [e for e in entries if e["action"] == "rate_limited"]


async def test_eleventh_message_in_a_minute_is_429(h, make_client, clock):
    c = make_client()
    assert [(await send(c, "s1")).status_code for _ in range(10)] == [503] * 10
    r = await send(c, "s1")
    assert r.status_code == 429
    assert 1 <= int(r.headers["retry-after"]) <= 60
    assert "წამში" in r.json()["detail"]
    assert (await send(c, "s2")).status_code == 503  # other session unaffected
    await send(c, "s1")
    limited = await limited_entries(h)
    assert len(limited) == 1  # not one entry per refusal
    assert limited[0]["detail"]["scope"] == "session" and limited[0]["detail"]["limit"] == 10
    clock[0] += 61
    assert (await send(c, "s1")).status_code == 503  # window passed


async def test_audit_once_per_key_per_minute(h, make_client, clock):
    c = make_client(per_session=1)
    assert (await send(c, "s1")).status_code == 503
    for _ in range(5):
        assert (await send(c, "s1")).status_code == 429
    clock[0] += 30
    assert (await send(c, "s1")).status_code == 429
    assert len(await limited_entries(h)) == 1
    clock[0] += 31  # the slot frees and the audit throttle expires
    assert (await send(c, "s1")).status_code == 503
    assert (await send(c, "s1")).status_code == 429
    assert len(await limited_entries(h)) == 2


async def test_per_ip_limit_and_raw_ip_never_logged(h, make_client):
    c = make_client(per_ip=3)
    codes = [(await send(c, f"s{i}")).status_code for i in range(5)]
    assert codes == [503, 503, 503, 429, 429]
    limited = await limited_entries(h)
    assert len(limited) == 1 and limited[0]["detail"]["scope"] == "ip"
    assert "127.0.0.1" not in str(limited[0]) and "testclient" not in str(limited[0])


async def test_zero_disables_both_limits(h, make_client):
    c = make_client(per_session=0, per_ip=0)
    codes = [(await send(c, "s1")).status_code for _ in range(40)]
    assert set(codes) == {503}
    assert await limited_entries(h) == []


async def test_validation_runs_before_the_limit(h, make_client):
    c = make_client(per_session=1)
    for _ in range(3):
        r = await c.post("/api/chat", json={"session_id": "s1", "message": "   "})
        assert r.status_code == 422
    assert (await send(c, "s1")).status_code == 503
