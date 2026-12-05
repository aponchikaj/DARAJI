"""AI-67: idle sessions and their cost counters are dropped after the TTL; busy and recent ones stay."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as NS

from daraji_backend.agent import usage
from daraji_backend.agent.shopper import CLEANUP_EVERY_S, SESSION_TTL_S, Shopper

T0 = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


class EchoLLM:
    provider, model = "gemini", "m"

    async def chat(self, *, system, messages, tools):
        return NS(content=[NS(type="text", text="კარგი")], stop_reason="end_turn")


def make(h, now: list[datetime]) -> Shopper:
    shopper = Shopper(h.service, EchoLLM())
    shopper.clock = lambda: now[0]
    return shopper


async def test_idle_session_is_removed_with_its_cost_counter(h):
    now = [T0]
    shopper = make(h, now)
    await shopper.chat("old", "გამარჯობა")
    usage._session_costs["old"] = 0.5
    assert shopper.cleanup(T0 + timedelta(seconds=SESSION_TTL_S - 1)) == []
    assert shopper.cleanup(T0 + timedelta(seconds=SESSION_TTL_S + 1)) == ["old"]
    assert "old" not in shopper.sessions
    assert "old" not in usage._session_costs and usage.session_cost("old") == 0.0
    expired = [e for e in h.service.audit.entries() if e["action"] == "session_expired"]
    assert expired and expired[-1]["detail"]["session"] == "old"


async def test_busy_session_is_kept(h):
    shopper = make(h, [T0])
    s = shopper.session("busy")
    s.busy, s.last_active = True, T0
    assert shopper.cleanup(T0 + timedelta(days=30)) == []
    assert "busy" in shopper.sessions


async def test_recent_session_is_kept_and_activity_refreshes_it(h):
    now = [T0]
    shopper = make(h, now)
    await shopper.chat("s", "ერთი")
    now[0] = T0 + timedelta(hours=5)
    await shopper.chat("s", "ორი")
    assert shopper.sessions["s"].last_active == now[0]
    assert shopper.cleanup(T0 + timedelta(hours=10)) == []  # 5 h after the last message
    assert shopper.cleanup(T0 + timedelta(hours=12)) == ["s"]


async def test_custom_ttl_and_zero_disables(h):
    shopper = make(h, [T0])
    shopper.session("s").last_active = T0
    assert shopper.cleanup(T0 + timedelta(days=365), ttl=0) == []
    assert shopper.cleanup(T0 + timedelta(seconds=61), ttl=60) == ["s"]


async def test_chat_sweeps_lazily_at_most_every_five_minutes(h):
    now = [T0]
    shopper = make(h, now)
    await shopper.chat("a", "გამარჯობა")  # first chat runs a sweep (nothing to drop)
    shopper.sessions["a"].last_active = T0 - timedelta(seconds=SESSION_TTL_S + 10)
    now[0] = T0 + timedelta(seconds=CLEANUP_EVERY_S - 1)
    await shopper.chat("b", "გამარჯობა")  # too soon: no sweep
    assert "a" in shopper.sessions
    now[0] = T0 + timedelta(seconds=CLEANUP_EVERY_S + 1)
    await shopper.chat("b", "კიდევ")
    assert "a" not in shopper.sessions and "b" in shopper.sessions
