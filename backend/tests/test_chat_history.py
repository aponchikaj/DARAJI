"""AI-68: server-side chat history for the UI and a reset that forgets only the conversation."""

from __future__ import annotations

from types import SimpleNamespace as NS

import httpx
import pytest

from daraji_backend.agent.shopper import Shopper
from daraji_backend.orchestrator.app import create_app


class TalkLLM:
    provider, model = "gemini", "m"

    async def chat(self, *, system, messages, tools):
        return NS(content=[NS(type="text", text="პასუხი")], stop_reason="end_turn")


@pytest.fixture
async def api(h):
    shopper = Shopper(h.service, TalkLLM())
    app = create_app(h.service, shopper, run_background=False)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        yield c, shopper


async def test_history_returns_user_and_agent_turns_without_internals(api):
    c, shopper = api
    await c.post("/api/chat", json={"session_id": "s1", "message": "გამარჯობა"})
    await c.post("/api/chat", json={"session_id": "s1", "message": "hello"})
    body = (await c.get("/api/chat/s1")).json()
    assert body["session_id"] == "s1" and body["busy"] is False
    assert [(t["turn"], t["role"]) for t in body["turns"]] == [(1, "user"), (1, "agent"), (2, "user"), (2, "agent")]
    assert body["turns"][0]["text"] == "გამარჯობა" and body["turns"][1]["text"] == "პასუხი"
    assert all(set(t) <= {"turn", "role", "text", "events", "error"} for t in body["turns"])
    assert shopper.sessions["s1"].marker not in str(body)


async def test_history_strips_approval_url_from_decision_events(api):
    c, shopper = api
    s = shopper.session("s4")
    shopper._log_turn(
        s,
        "buy",
        {"reply": "ok", "events": [{"type": "decision", "outcome": "ALLOW", "approval_url": "http://tbc/x"}]},
    )
    body = (await c.get("/api/chat/s4")).json()
    assert body["turns"][1]["events"] == [{"type": "decision", "outcome": "ALLOW"}]


async def test_history_survives_a_restart(api, h):
    c, _ = api
    await c.post("/api/chat", json={"session_id": "s5", "message": "გამარჯობა"})
    restarted = Shopper(h.service, TalkLLM())
    app = create_app(h.service, restarted, run_background=False)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c2:
        body = (await c2.get("/api/chat/s5")).json()
    assert [t["text"] for t in body["turns"]] == ["გამარჯობა", "პასუხი"]


async def test_unknown_session_is_an_empty_history_not_an_error(api):
    c, shopper = api
    r = await c.get("/api/chat/never-seen")
    assert r.status_code == 200 and r.json()["turns"] == []
    assert "never-seen" not in shopper.sessions


async def test_bad_session_id_is_422(api):
    c, _ = api
    assert (await c.get("/api/chat/bad.id")).status_code == 422
    assert (await c.post("/api/chat/bad.id/reset")).status_code == 422


async def test_reset_clears_memory_and_row_and_audits(api, h):
    c, shopper = api
    await c.post("/api/chat", json={"session_id": "s2", "message": "hi"})
    assert h.service.db.load_session("s2") is not None
    r = await c.post("/api/chat/s2/reset")
    assert r.status_code == 200 and r.json() == {"reset": True}
    assert "s2" not in shopper.sessions and h.service.db.load_session("s2") is None
    assert (await c.get("/api/chat/s2")).json()["turns"] == []
    audit = (await c.get("/api/audit", params={"full": "true"})).json()
    assert audit["chain_ok"] is True and "chat_reset" in [e["action"] for e in audit["entries"]]


async def test_reset_of_a_busy_session_is_409(api):
    c, shopper = api
    shopper.session("s3").busy = True
    assert (await c.post("/api/chat/s3/reset")).status_code == 409
    assert "s3" in shopper.sessions


async def test_routes_are_503_in_mock_mode(h):
    assert (await h.api.get("/api/chat/s1")).status_code == 503
    assert (await h.api.post("/api/chat/s1/reset")).status_code == 503
