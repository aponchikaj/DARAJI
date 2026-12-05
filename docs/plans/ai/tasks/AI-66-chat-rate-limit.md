# AI-66 Chat rate limit Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One chat session cannot send more than 10 messages a minute and one client address no more than 30, so a loop or abuse cannot drain the Gemini quota (each message is up to 12 LLM calls) and trigger the backup.

**Architecture:** New small module `backend/src/daraji_backend/orchestrator/ratelimit.py` with `SlidingWindow` (deque of timestamps per key, injected clock). `create_app` in `orchestrator/app.py` creates two windows from settings and checks them at the top of `POST /api/chat`, after body validation (AI-63) and before `shopper.chat`. On refusal: 429, header `Retry-After: <seconds>`, Georgian detail, and one audit entry `rate_limited` (actor `orchestrator`; detail: scope, key hash prefix, limit) at most once per key per window so the audit chain is not flooded. The steps poll (`GET /api/chat/{id}/steps`, 1 request per second) is not limited. Client address: `request.client.host` (no `X-Forwarded-For` trust; behind a proxy this is the proxy address, noted below).

**Tech Stack:** FastAPI `Request`/`JSONResponse`, `collections.deque`, pytest-asyncio; a stub shopper because `h` has `shopper=None`.

**Spec:** tasks.json AI-66. Cost context: `agent/usage.py` `budget_exceeded` already caps spend per session; this caps request rate.

## Global Constraints

- In-memory only (restart resets it); no new dependency. Limits are settings with `.env.example` entries: `CHAT_RATE_PER_SESSION=10`, `CHAT_RATE_PER_IP=30`, `CHAT_RATE_WINDOW_S=60`; `0` disables a limit.
- A rate-limited request must not touch the Shopper, the LLM or `Session.busy`.
- Keys never contain the raw IP in the audit entry: log `sha256(ip)[:8]`.
- The window map is pruned (drop empty deques) so a stream of distinct keys cannot grow it without bound.
- Georgian user text; ruff; pytest.

## Files

- Create: `backend/src/daraji_backend/orchestrator/ratelimit.py`, `backend/tests/test_rate_limit.py`
- Modify: `backend/src/daraji_backend/config.py`, `backend/.env.example`, `backend/src/daraji_backend/orchestrator/app.py`
- Modify (frontend): `frontend/src/api/client.ts` (`ApiError.retryAfter`), `frontend/src/api/client.test.ts`, chat toast text keys

## Interfaces

- Produces: `SlidingWindow(limit, window_s, clock=time.monotonic)` with `hit(key) -> float | None` (None = allowed, else seconds until the oldest hit expires) and `prune()`.
- Produces: HTTP 429 `{"detail": "ძალიან ბევრი შეტყობინება; სცადე <n> წამში"}` + `Retry-After`.

---

### Task 1: Window logic, failing test first

- [ ] **Step 1: `backend/tests/test_rate_limit.py` (part 1, no DB)**

```python
from daraji_backend.orchestrator.ratelimit import SlidingWindow


def test_window_allows_limit_then_blocks_then_recovers():
    now = [0.0]
    w = SlidingWindow(3, 60, clock=lambda: now[0])
    assert [w.hit("a") for _ in range(3)] == [None, None, None]
    wait = w.hit("a")
    assert wait is not None and 59 <= wait <= 60
    assert w.hit("b") is None  # other keys unaffected
    now[0] = 61
    assert w.hit("a") is None


def test_blocked_hits_do_not_extend_the_window():
    now = [0.0]
    w = SlidingWindow(1, 60, clock=lambda: now[0])
    assert w.hit("a") is None
    for t in (10, 20, 30):
        now[0] = t
        assert w.hit("a") is not None
    now[0] = 61
    assert w.hit("a") is None


def test_zero_limit_disables():
    assert all(SlidingWindow(0, 60).hit("a") is None for _ in range(100))


def test_prune_drops_idle_keys():
    now = [0.0]
    w = SlidingWindow(2, 60, clock=lambda: now[0])
    for i in range(50):
        w.hit(f"k{i}")
    now[0] = 120
    w.prune()
    assert len(w) == 0
```

- [ ] **Step 2:** `cd backend && uv run pytest -q tests/test_rate_limit.py` -> ImportError. 

### Task 2: Implement the window

- [ ] **Step 1: `ratelimit.py`**

```python
"""In-memory sliding-window rate limit (AI-66). One deque of hit times per key."""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable


class SlidingWindow:
    def __init__(self, limit: int, window_s: float, clock: Callable[[], float] = time.monotonic):
        self.limit, self.window_s, self.clock = limit, window_s, clock
        self._hits: dict[str, deque[float]] = {}

    def __len__(self) -> int:
        return len(self._hits)

    def hit(self, key: str) -> float | None:
        """Record one request. None = allowed; otherwise seconds until a slot frees (blocked hits are not recorded)."""
        if self.limit <= 0:
            return None
        now = self.clock()
        q = self._hits.setdefault(key, deque())
        while q and now - q[0] >= self.window_s:
            q.popleft()
        if len(q) >= self.limit:
            return max(self.window_s - (now - q[0]), 0.0)
        q.append(now)
        return None

    def prune(self) -> None:
        now = self.clock()
        for key in [k for k, q in self._hits.items() if not q or now - q[-1] >= self.window_s]:
            del self._hits[key]
```

- [ ] **Step 2:** tests of part 1 pass. Commit `Backend: sliding-window rate limiter (AI-66)`.

### Task 3: Route integration, failing test first

- [ ] **Step 1: add to `test_rate_limit.py`**

```python
import httpx
import pytest

from daraji_backend.orchestrator.app import create_app


class StubShopper:
    def __init__(self):
        self.calls = 0

    async def chat(self, session_id, message, lang):
        self.calls += 1
        return {"reply": "ok", "events": []}


@pytest.fixture
def limited(h):
    h.service.s.CHAT_RATE_PER_SESSION, h.service.s.CHAT_RATE_PER_IP = 10, 30
    stub = StubShopper()
    app = create_app(h.service, stub, run_background=False)
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
    yield client, stub
    # client closed by GC; the harness closes its own


async def send(client, sid):
    return await client.post("/api/chat", json={"session_id": sid, "message": "hi"})


async def test_eleventh_message_in_a_minute_is_429_and_others_unaffected(limited, h):
    client, stub = limited
    assert all((await send(client, "s1")).status_code == 200 for _ in range(10))
    r = await send(client, "s1")
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1
    assert "წამში" in r.json()["detail"]
    assert stub.calls == 10  # the refused request never reached the shopper
    assert (await send(client, "s2")).status_code == 200
    actions = [e["action"] for e in (await h.api.get("/api/audit")).json()["entries"]]
    assert actions.count("rate_limited") == 1  # not one entry per refusal
    await send(client, "s1")
    actions = [e["action"] for e in (await h.api.get("/api/audit")).json()["entries"]]
    assert actions.count("rate_limited") == 1


async def test_per_ip_limit(limited, h):
    client, _ = limited
    h.service.s.CHAT_RATE_PER_IP = 3
    app = create_app(h.service, StubShopper(), run_background=False)  # rebuild: windows read settings at creation
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
    codes = [(await send(client, f"s{i}")).status_code for i in range(5)]
    assert codes == [200, 200, 200, 429, 429]
```

- [ ] **Step 2:** FAIL (no limiting). 
- [ ] **Step 3: settings + route.** `config.py`: `CHAT_RATE_PER_SESSION: int = Field(10, ge=0)`, `CHAT_RATE_PER_IP: int = Field(30, ge=0)`, `CHAT_RATE_WINDOW_S: float = Field(60, gt=0)`; `.env.example` lines. In `create_app`:

```python
    from daraji_backend.orchestrator.ratelimit import SlidingWindow

    s = service.s
    per_session = SlidingWindow(s.CHAT_RATE_PER_SESSION, s.CHAT_RATE_WINDOW_S)
    per_ip = SlidingWindow(s.CHAT_RATE_PER_IP, s.CHAT_RATE_WINDOW_S)
    limited_logged: dict[str, float] = {}
```

and replace the `chat` route:

```python
    @app.post("/api/chat")
    async def chat(body: ChatIn, request: Request):
        if not shopper:
            raise HTTPException(503, "Shopper გამორთულია (LLM_PROVIDER=mock)")
        ip = request.client.host if request.client else "unknown"
        for scope, win, key in (("session", per_session, body.session_id), ("ip", per_ip, ip)):
            wait = win.hit(key)
            if wait is None:
                continue
            tag = f"{scope}:{hashlib.sha256(key.encode()).hexdigest()[:8]}"
            now = time.monotonic()
            if now - limited_logged.get(tag, -1e9) >= s.CHAT_RATE_WINDOW_S:
                limited_logged[tag] = now
                service.audit.append(None, "orchestrator", "rate_limited", {"scope": scope, "key": tag[-8:], "limit": win.limit})
            secs = max(int(wait) + 1, 1)
            return JSONResponse(
                {"detail": f"ძალიან ბევრი შეტყობინება; სცადე {secs} წამში"}, status_code=429, headers={"Retry-After": str(secs)}
            )
        return await shopper.chat(body.session_id, body.message, body.lang)
```

(`import hashlib`, `import time` at the top; in the ticker loop add `per_session.prune(); per_ip.prune(); limited_logged.clear()` every tick of 30 s is overkill: prune inside the route every 100th hit is enough, or in `ticker`.) Note the 503 check stays first so mock mode is unchanged.

- [ ] **Step 4:** `uv run pytest -q tests/test_rate_limit.py tests/test_chat_api.py tests/test_shopper.py`, full suite, `uv run ruff check .`. Commit `Backend: chat rate limit per session and per client (AI-66)`.

### Task 4: Frontend

- [ ] **Step 1:** `ApiError` gains `retryAfter?: number` read from the `Retry-After` header in `request()` for status 429; test in `client.test.ts` with a mocked `fetch` returning 429 + header. `useChat.onError` already puts `error.message` (the Georgian detail) into the transcript; add the retry hint through AI-64's `retryable: true`.
- [ ] **Step 2:** `npm run build && npm run lint && npm test`; commit `Frontend: read Retry-After on 429 (AI-66)`.

## Acceptance

- 11th message in a minute -> 429 with `Retry-After`; session `s2` unaffected; Shopper not called for refused requests; one `rate_limited` audit entry per key per window.
- Window map does not grow without bound (prune test).

## Risks

- Behind a reverse proxy every user shares one IP: raise `CHAT_RATE_PER_IP` or set it to 0 on such a host (Render). Do not trust `X-Forwarded-For` without a configured proxy list.
- The check runs before `Session.busy`, so a double-click counts twice; acceptable.
- `limited` fixture in the test builds a second app on the same service: `create_app` registers an exception handler and CORS on the new app only, so it is safe, but the lifespan ticker is off (`run_background=False`).

## Owner notes

Backend P1, small. Coordinate `app.py` edits with AI-63 (landed first) and AI-65.
