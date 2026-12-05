# AI-67 Session TTL and memory cleanup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Idle chat sessions (and their LLM cost counters) are dropped from memory after a TTL, and a session that is running a turn is never dropped.

**Architecture:** `Shopper.sessions: dict[str, Session]` (`agent/shopper.py`) grows with every distinct `session_id`; `agent/usage.py` keeps `_session_costs: dict[str, float]` (summed `cost_usd` per session, used by `budget_exceeded`). Neither is ever pruned until AI-20 persists sessions. Add `Session.last_active: float` (monotonic seconds, set in `Shopper.chat` on entry and in `finally`), `Shopper.sweep(now=None) -> list[str]` that removes sessions with `not busy and now - last_active > SESSION_TTL_S`, and `usage.forget_session(session_id)`. `create_app`'s `ticker` (`orchestrator/app.py`) calls `shopper.sweep()` every tick (`TBC_POLL_INTERVAL_SECONDS`). The Shopper takes an injectable `clock` for tests. With AI-20 the in-memory copy is a cache: the sweep only evicts, the persisted row stays.

**Tech Stack:** pytest-asyncio, the `ScriptedLLM` pattern from `backend/tests/test_shopper.py`, `h` harness.

**Spec:** tasks.json AI-67; `usage.py` module docstring; AI-20 plan for persistence.

## Global Constraints

- Never delete a busy session (a turn in flight holds `Session.busy`; deleting it would lose live steps and leak the tool loop).
- Setting `SESSION_TTL_HOURS=6` (`0` disables) in `config.py` and `.env.example`.
- `demo_reset` in `app.py` already clears `shopper.sessions`; also call `usage.reset_session_costs()` there so a reset does not keep old budgets.
- No money path is touched. Sweeping removes a session's open checkouts from memory only; Policy would refuse a stale checkout anyway (P5), and a fresh chat starts a new mandate.
- ruff, pytest; audit entry `session_expired` (actor `shopper`, detail: session id, idle seconds) is written per evicted session so history is explainable.

## Files

- Modify: `backend/src/daraji_backend/agent/shopper.py` (`Session`, `Shopper.__init__`, `chat`, new `sweep`)
- Modify: `backend/src/daraji_backend/agent/usage.py` (`forget_session`)
- Modify: `backend/src/daraji_backend/orchestrator/app.py` (`ticker`, `demo_reset`), `config.py`, `.env.example`
- Create: `backend/tests/test_session_ttl.py`

## Interfaces

- Produces: `Shopper(service, llm, clock=time.monotonic)`; `Shopper.sweep(now: float | None = None) -> list[str]`; `usage.forget_session(session_id: str) -> None`; `Session.last_active`.

---

### Task 1: Failing tests

- [ ] **Step 1: `backend/tests/test_session_ttl.py`**

```python
"""AI-67: idle sessions and their cost counters are dropped after the TTL; busy ones never."""

from __future__ import annotations

from types import SimpleNamespace as NS

from daraji_backend.agent import usage
from daraji_backend.agent.shopper import Shopper


class EchoLLM:
    provider, model = "gemini", "m"

    async def chat(self, *, system, messages, tools):
        return NS(content=[NS(type="text", text="კარგი")], stop_reason="end_turn")


def make(h, clock):
    h.service.s.SESSION_TTL_HOURS = 6
    return Shopper(h.service, EchoLLM(), clock=lambda: clock[0])


async def test_idle_session_is_removed_after_ttl_and_its_cost_forgotten(h):
    clock = [1000.0]
    shopper = make(h, clock)
    await shopper.chat("old", "hi")
    usage._session_costs["old"] = 0.5
    clock[0] += 6 * 3600 - 1
    assert shopper.sweep() == []
    clock[0] += 2
    assert shopper.sweep() == ["old"]
    assert "old" not in shopper.sessions and usage.session_cost("old") == 0.0
    actions = [e["action"] for e in h.service.audit.entries()]
    assert "session_expired" in actions


async def test_busy_session_is_never_removed(h):
    clock = [0.0]
    shopper = make(h, clock)
    shopper.session("busy").busy = True
    shopper.session("busy").last_active = 0.0
    clock[0] = 100 * 3600
    assert shopper.sweep() == [] and "busy" in shopper.sessions


async def test_activity_refreshes_the_clock(h):
    clock = [0.0]
    shopper = make(h, clock)
    await shopper.chat("s", "one")
    clock[0] = 5 * 3600
    await shopper.chat("s", "two")
    clock[0] = 10 * 3600  # 5 h after the last message
    assert shopper.sweep() == []


async def test_ttl_zero_disables_the_sweep(h):
    clock = [0.0]
    shopper = make(h, clock)
    h.service.s.SESSION_TTL_HOURS = 0
    await shopper.chat("s", "hi")
    clock[0] = 10_000 * 3600
    assert shopper.sweep() == []
```

- [ ] **Step 2:** `cd backend && uv run pytest -q tests/test_session_ttl.py 2>&1 | tail -n 12` -> FAIL (`clock` kwarg, `sweep`).

### Task 2: Implement

- [ ] **Step 1: `usage.py`**

```python
def forget_session(session_id: str) -> None:
    """AI-67: drop a session's in-memory cost counter (the llm_calls rows stay in the database)."""
    _session_costs.pop(session_id, None)
```

- [ ] **Step 2: `shopper.py`.** `import time`; `Session` gets `last_active: float = 0.0`. `__init__(self, service, llm, clock=time.monotonic)` stores `self.clock`. `session()`:

```python
    def session(self, session_id: str) -> Session:
        s = self.sessions.get(session_id)
        if s is None:
            s = self.sessions[session_id] = Session(session_id, last_active=self.clock())
        return s
```

In `chat`, set `s.last_active = self.clock()` right after `s.busy = True` and again in the `finally`. Add:

```python
    def sweep(self, now: float | None = None) -> list[str]:
        """AI-67: evict sessions idle longer than SESSION_TTL_HOURS; busy sessions stay."""
        ttl = self.service.s.SESSION_TTL_HOURS * 3600
        if ttl <= 0:
            return []
        now = self.clock() if now is None else now
        gone = [sid for sid, s in self.sessions.items() if not s.busy and now - s.last_active > ttl]
        for sid in gone:
            idle = round(now - self.sessions[sid].last_active)
            del self.sessions[sid]
            usage.forget_session(sid)
            self.service.audit.append(None, "shopper", "session_expired", {"session": sid, "idle_s": idle})
        return gone
```

- [ ] **Step 3: `config.py`** `SESSION_TTL_HOURS: float = Field(6, ge=0)`; `.env.example`. **`app.py`** `ticker`: after `await service.tick()` add `if shopper: shopper.sweep()` (inside the same try). `demo_reset`: add `usage.reset_session_costs()` after `shopper.sessions.clear()`.
- [ ] **Step 4:** Run the new tests, `tests/test_shopper.py`, `tests/test_llm_usage.py`, full suite, `ruff check`. Commit `git -c commit.gpgsign=false commit -m "Backend: expire idle chat sessions and their cost counters (AI-67)"`.

## Acceptance

- Idle session removed after TTL with an audit entry; cost counter gone; busy session never removed; activity extends life; TTL 0 disables.
- Existing shopper, usage and demo-reset tests unchanged.

## Risks

- A user returning after 6 h loses the in-memory conversation (UI transcript remains in `localStorage`). With AI-20 the session reloads from Postgres; until then the UI should tolerate a fresh agent: AI-68's hydrate rule (never wipe local turns when the server has none) covers it.
- `last_active` uses a monotonic clock: it is meaningless across restarts, which is fine because sessions are not persisted yet. When AI-20 lands, persist wall-clock `updated_at` instead and compute idle time from it.
- `tick` interval is `TBC_POLL_INTERVAL_SECONDS` (5 s): sweeping is O(sessions), trivial.

## Owner notes

Backend P1, 1 hour. Touches `shopper.py` like AI-64 and AI-68: land AI-64 first, rebase.
