"""Shopper chat under concurrency: one turn per session, valid history after cancel, many sessions at once."""

from __future__ import annotations

import asyncio
import itertools
import time
from datetime import timedelta
from types import SimpleNamespace as NS

from daraji_backend.agent.shopper import Shopper
from tests.stress._helpers import assert_chain, dangling_tool_use, pct

_ids = itertools.count()


def _tool(name: str, **args):
    return NS(content=[NS(type="tool_use", id=f"tu_{next(_ids)}", name=name, input=args)], stop_reason="tool_use")


def _text(text: str):
    return NS(content=[NS(type="text", text=text)], stop_reason="end_turn")


class SearchThenAnswerLLM:
    """Stateless script shared by every session: user text -> search_products, tool results -> answer.

    `gate` (if set) parks every first call until it opens; `yields` interleaves the sessions.
    """

    provider, model = "fake", "fake-1"

    def __init__(self, gate: asyncio.Event | None = None, yields: int = 2):
        self.gate, self.yields, self.calls = gate, yields, 0
        self.entered = asyncio.Event()

    async def chat(self, *, system, messages, tools):
        self.calls += 1
        for _ in range(self.yields):
            await asyncio.sleep(0)
        last = messages[-1]["content"]
        if isinstance(last, str):
            self.entered.set()
            if self.gate is not None:
                await self.gate.wait()
            return _tool("search_products", query="ყურსასმენი", max_price=300)
        return _text("ვიპოვე რამდენიმე ვარიანტი")


async def test_concurrent_chat_on_one_session_runs_one_turn(h):
    gate = asyncio.Event()
    llm = SearchThenAnswerLLM(gate)
    shopper = Shopper(h.service, llm)
    first = asyncio.create_task(shopper.chat("same", "მოძებნე ყურსასმენი"))
    await llm.entered.wait()
    others = await asyncio.gather(*(shopper.chat("same", f"კიდევ {i}") for i in range(25)))
    assert all(o.get("busy") and o.get("retryable") for o in others)
    assert shopper.sessions["same"].busy is True
    gate.set()
    out = await first
    assert out["reply"] == "ვიპოვე რამდენიმე ვარიანტი" and not out.get("error")
    s = shopper.sessions["same"]
    assert s.busy is False and s.turn == 1  # the refused calls never started a turn
    assert not dangling_tool_use(s.messages)
    assert [m["role"] for m in s.messages] == ["user", "assistant", "user", "assistant"]
    # a second wave after the turn: exactly one more turn runs
    gate.clear()
    second = asyncio.create_task(shopper.chat("same", "ახლა?"))
    await asyncio.sleep(0.01)
    busy = await asyncio.gather(*(shopper.chat("same", "x") for _ in range(10)))
    gate.set()
    await second
    assert all(o.get("busy") for o in busy) and shopper.sessions["same"].turn == 2
    assert not dangling_tool_use(h.service.db.load_session("same")["messages"])
    assert_chain(h)


async def test_cancel_mid_tool_under_concurrent_callers_leaves_a_clean_session(h):
    llm = SearchThenAnswerLLM()
    shopper = Shopper(h.service, llm)
    await shopper.chat("cx", "გამარჯობა")
    before = list(shopper.sessions["cx"].messages)
    started, never = asyncio.Event(), asyncio.Event()

    async def stuck_tool(s, **kw):
        started.set()
        await never.wait()  # the client disconnects while the merchant call hangs

    real_tool = shopper._t_search_products
    shopper._t_search_products = stuck_tool
    task = asyncio.create_task(shopper.chat("cx", "მოძებნე"))
    await started.wait()
    during = await asyncio.gather(*(shopper.chat("cx", "?") for _ in range(10)))
    assert all(o.get("busy") for o in during)
    assert shopper.sessions["cx"].busy is True and shopper.event_hub._channels["cx"].busy is True
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    else:  # pragma: no cover - the cancel must reach the turn
        raise AssertionError("turn was not cancelled")
    s = shopper.sessions["cx"]
    assert s.busy is False and s.messages == before and not dangling_tool_use(s.messages)
    assert shopper.event_hub._channels["cx"].busy is False  # the "final" event was published
    assert not dangling_tool_use(h.service.db.load_session("cx")["messages"])
    # the session works again, also under a burst
    shopper._t_search_products = real_tool
    outs = await asyncio.gather(*(shopper.chat("cx", "მოძებნე ისევ") for _ in range(5)))
    assert sum(not o.get("busy") for o in outs) == 1
    assert not dangling_tool_use(shopper.sessions["cx"].messages)
    assert_chain(h)


async def test_cancel_many_running_turns_at_once(h):
    gate = asyncio.Event()
    shopper = Shopper(h.service, SearchThenAnswerLLM(gate))
    tasks = [asyncio.create_task(shopper.chat(f"c{i}", "მოძებნე")) for i in range(40)]
    await asyncio.sleep(0.05)
    for t in tasks[::2]:
        t.cancel()
    gate.set()
    results = await asyncio.gather(*tasks, return_exceptions=True)
    assert all(isinstance(r, asyncio.CancelledError) for r in results[::2])
    assert all(isinstance(r, dict) and not r.get("error") for r in results[1::2])
    for i in range(40):
        s = shopper.sessions[f"c{i}"]
        assert s.busy is False and not dangling_tool_use(s.messages)
        assert (len(s.messages) == 0) if i % 2 == 0 else (len(s.messages) == 4)
    assert all(not ch.busy and not ch.queues for ch in shopper.event_hub._channels.values())


async def test_200_sessions_with_short_turns_concurrently(h):
    sessions, turns = 200, 2
    shopper = Shopper(h.service, SearchThenAnswerLLM(yields=3))
    latencies: list[float] = []

    async def user(i: int):
        for t in range(turns):
            t0 = time.perf_counter()
            out = await shopper.chat(f"load-{i}", f"მოძებნე ყურსასმენი {t}")
            latencies.append(time.perf_counter() - t0)
            assert not out.get("error"), out

    t0 = time.perf_counter()
    await asyncio.gather(*(user(i) for i in range(sessions)))
    wall = time.perf_counter() - t0
    print(
        f"\n[chat load] {sessions} sessions x {turns} turns: wall {wall:.2f}s, "
        f"p50 {pct(latencies, 50) * 1000:.0f} ms, p95 {pct(latencies, 95) * 1000:.0f} ms, "
        f"max {max(latencies) * 1000:.0f} ms, sessions in memory {len(shopper.sessions)}"
    )
    assert len(latencies) == sessions * turns
    assert len(shopper.sessions) == sessions
    for s in shopper.sessions.values():
        assert s.busy is False and s.turn == turns and not dangling_tool_use(s.messages)
    assert len(shopper.event_hub._channels) == sessions
    assert all(not ch.queues and not ch.busy for ch in shopper.event_hub._channels.values())
    # idle expiry frees every session and its event channel
    gone = shopper.cleanup(now=shopper.clock() + timedelta(days=2), ttl=3600)
    assert len(gone) == sessions and shopper.sessions == {} and shopper.event_hub._channels == {}
    rows = assert_chain(h)
    assert sum(r["action"] == "tool:search_products" for r in rows) == sessions * turns
    assert pct(latencies, 95) < 20.0  # generous: the whole burst shares one event loop and one DB connection
