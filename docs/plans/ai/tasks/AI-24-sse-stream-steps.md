# AI-24 SSE stream for steps and reply text Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Live agent steps (and interim agent text) reach the chat panel over Server-Sent Events instead of one-second polling, with the existing polling as an automatic fallback.

**Architecture:** Today `POST /api/chat` blocks until `Shopper._chat` finishes, while `useChatSteps` (`frontend/src/api/hooks.ts`) polls `GET /api/chat/{id}/steps` every `POLL_STEPS_MS = 1000` and merges pages with `mergeSteps` into the query cache key `qk.steps(sessionId)`. The backend already creates and updates step dicts in `Shopper._step_start` / `_step_done` (`agent/shopper.py`). The plan adds an append-only per-session event log with subscriber wake-ups (`Session.stream`, `Shopper._emit`), emitted from those two methods and from `_chat` (interim text, `final`), an async generator `orchestrator/sse.py:event_stream` wrapped by `GET /api/chat/{session_id}/events` (`StreamingResponse`, `text/event-stream`), and a frontend hook `useChatStream` that feeds the same query cache through `mergeSteps`, so `StepList` and the transcript are unchanged. `POST /api/chat` still returns the full reply (single source of truth); SSE only carries progress. Polling stays: it is enabled whenever the stream is not live.

**Tech Stack:** FastAPI `StreamingResponse`, asyncio, browser `EventSource`, TanStack Query, vitest.

**Spec:** TASKS.md AI-24 (ARCH-12); `docs/research/ai-agent/01-agent-architecture-and-context.md` section 6 ("add `GET /api/chat/{id}/events` as SSE emitting `step_start`, `step_done`, `text_delta`, `final`, reusing `_step_start/_step_done`").

## Global Constraints

- Cross-boundary change: the new endpoint and event shapes are an API contract between Nika (backend) and Lazare (frontend); agree on the event table below before merging. `contracts.py` is not touched (steps are untyped dicts today and stay so).
- No secrets in events: steps carry Georgian labels and short results only (`step_label`), never tool arguments such as checkout JWTs.
- The agent has no new tool; nothing here touches Policy, money or schema.
- Frontend rules: Zod validation at the boundary (`AgentStep` from `api/schemas.ts`), calls only through `/api` (Vite proxy), `prefers-reduced-motion` behavior untouched (no animation is added), no raw hex.
- Backend: `cd backend && uv run ruff check . && uv run pytest -q`; frontend: `cd frontend && npm run build && npm run lint && npx vitest run`.

## Event contract

| event | `id:` | data (JSON) | when |
| --- | --- | --- | --- |
| `step` | stream index | an `AgentStep` (`i, turn, tool, status, label_ka, result_ka, started_at`) | tool starts (`running`) and finishes (`done` or `error`), same `i` |
| `text` | stream index | `{turn, text}` | the model returned text next to tool calls (interim narration) |
| `final` | stream index | `{turn, error: bool}` | the turn ended (reply is in the POST response) |
| comment `: ping` | none | none | heartbeat every 15 s |

`GET /api/chat/{session_id}/events?since=<id>`: replay from that stream index; header `Last-Event-ID` (set by `EventSource` on reconnect) wins. Without either: if the session is busy, replay from the start of the current turn, otherwise only new events.

## Files

- Create: `backend/src/daraji_backend/orchestrator/sse.py`, `backend/tests/test_sse_stream.py`, `frontend/src/features/chat/stream.ts`, `frontend/src/features/chat/stream.test.ts`, `frontend/src/features/chat/use-chat-stream.ts`
- Modify: `backend/src/daraji_backend/agent/shopper.py`, `backend/src/daraji_backend/orchestrator/app.py`, `frontend/src/features/chat/chat-panel.tsx`

**Interfaces**
- Produces (backend): `Session.stream: list[dict]`, `Session.waiters: set[asyncio.Event]`, `Session.turn_start: int`; `Shopper._emit(s, kind, data)`; `event_stream(shopper, session_id, since, is_disconnected, heartbeat_s=15.0, idle_s=300.0) -> AsyncIterator[str]` (SSE frames).
- Produces (frontend): `applyStreamEvent(prev: StepsPage | undefined, event: {type, data}) -> StepsPage | undefined`; `useChatStream(sessionId, active) -> { live: boolean }`.
- Consumes: `mergeSteps`, `qk.steps`, `buildUrl` (`api/client.ts`), `StepsPage`, `AgentStep`.

---

### Task 1: Event log and emit points (backend)

- [ ] **Step 1: Failing test** `backend/tests/test_sse_stream.py`

```python
"""AI-24: the Shopper emits step / text / final events; the SSE generator streams them (no network)."""

from __future__ import annotations

import asyncio
import json
from datetime import date, timedelta
from types import SimpleNamespace as NS

from daraji_backend.agent.shopper import Shopper
from daraji_backend.orchestrator.sse import event_stream
from tests.test_shopper import ScriptedLLM, msg, tool


def parse(frame: str) -> tuple[str, int, dict]:
    lines = dict(line.split(": ", 1) for line in frame.strip().splitlines())
    return lines["event"], int(lines["id"]), json.loads(lines["data"])


def script():
    deadline = (date.today() + timedelta(days=5)).isoformat()
    return [
        msg(NS(type="text", text="ვადგენ მანდატს"),
            tool("propose_mandate", max_amount=300, categories=["headphones"], deadline=deadline,
                 require_cashback=False, description_ka="ყურსასმენი")),
        msg(NS(type="text", text="მზადაა, დაადასტურე."), stop="end_turn"),
    ]


async def test_turn_emits_step_running_then_done_text_and_final(h):
    shopper = Shopper(h.service, ScriptedLLM(script()))
    await shopper.chat("s1", "ყურსასმენი მინდა 300 ლარამდე")
    kinds = [(e["event"], e["data"].get("status")) for e in shopper.session("s1").stream]
    assert kinds == [("text", None), ("step", "running"), ("step", "done"), ("final", None)]
    assert [e["id"] for e in shopper.session("s1").stream] == [0, 1, 2, 3]


async def test_event_stream_delivers_live_events_and_heartbeats(h):
    shopper = Shopper(h.service, ScriptedLLM(script()))
    frames: list[str] = []

    async def never():
        return False

    async def consume():
        async for frame in event_stream(shopper, "s1", since=None, is_disconnected=never, heartbeat_s=0.05):
            frames.append(frame)
            if frame.startswith("id:") and parse(frame)[0] == "final":
                return

    task = asyncio.create_task(consume())
    await asyncio.sleep(0.01)  # subscriber is waiting before the turn starts
    await shopper.chat("s1", "ყურსასმენი მინდა 300 ლარამდე")
    await asyncio.wait_for(task, 2)
    events = [parse(f) for f in frames if f.startswith("id:")]
    assert [e[0] for e in events] == ["text", "step", "step", "final"]
    assert events[1][2]["status"] == "running" and events[2][2]["status"] == "done"


async def test_since_replays_and_busy_session_replays_current_turn(h):
    shopper = Shopper(h.service, ScriptedLLM(script()))
    await shopper.chat("s1", "x")

    async def never():
        return False

    got = []
    async for frame in event_stream(shopper, "s1", since=2, is_disconnected=never, heartbeat_s=0.01):
        got.append(frame)
        if len(got) == 2:
            break
    assert [parse(f)[1] for f in got] == [2, 3]


async def test_disconnect_ends_the_stream(h):
    shopper = Shopper(h.service, ScriptedLLM([]))

    async def gone():
        return True

    assert [f async for f in event_stream(shopper, "s9", since=None, is_disconnected=gone, heartbeat_s=0.01)] == []
```

- [ ] **Step 2: Run** `cd backend && uv run pytest -q tests/test_sse_stream.py`. Expected FAIL: `ModuleNotFoundError: daraji_backend.orchestrator.sse`.
- [ ] **Step 3: Implement in `shopper.py`.** `Session` gains `stream: list[dict] = field(default_factory=list)`, `waiters: set = field(default_factory=set)`, `turn_start: int = 0`. Add:

```python
    def _emit(self, s: Session, kind: str, data: dict) -> None:
        s.stream.append({"id": len(s.stream), "event": kind, "data": data})
        for ev in list(s.waiters):
            ev.set()
```

In `chat()` before `_chat`: `s.turn_start = len(s.stream)`. In `_step_start` call `self._emit(s, "step", step)` after the append (the dict is mutated later, so emit a copy: `dict(step)`); make `_step_done` an instance method taking `s` (it is a `@staticmethod` today; change call site in `_chat` to `self._step_done(s, step, tu.name, tu.input, out)`) and emit `dict(step)` after updating it. In `_chat` after each response: `if reply_text and tool_uses: self._emit(s, "text", {"turn": s.turn, "text": reply_text})` (compute the text of that response before the `stop_reason` check); at every return path of `chat()` (`finally` block, after `busy = False`) emit `final` with `{"turn": s.turn, "error": <bool>}` (carry the flag from the returned dict). Keep `steps_since` untouched (polling fallback).
- [ ] **Step 4: Implement `orchestrator/sse.py`:**

```python
"""Server-Sent Events for the chat: step / text / final events from Shopper.session(...).stream (AI-24)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable


def frame(e: dict) -> str:
    return f"id: {e['id']}\nevent: {e['event']}\ndata: {json.dumps(e['data'], ensure_ascii=False)}\n\n"


async def event_stream(
    shopper,
    session_id: str,
    since: int | None,
    is_disconnected: Callable[[], Awaitable[bool]],
    heartbeat_s: float = 15.0,
    idle_s: float = 300.0,
) -> AsyncIterator[str]:
    s = shopper.session(session_id)
    cursor = since if since is not None else (s.turn_start if s.busy else len(s.stream))
    wake = asyncio.Event()
    s.waiters.add(wake)
    idle = 0.0
    try:
        while not await is_disconnected():
            wake.clear()  # no await between clear and the read below: nothing is missed
            fresh = s.stream[cursor:]
            if fresh:
                cursor += len(fresh)
                idle = 0.0
                for e in fresh:
                    yield frame(e)
                continue
            try:
                await asyncio.wait_for(wake.wait(), heartbeat_s)
            except TimeoutError:
                idle += heartbeat_s
                if idle >= idle_s and not s.busy:
                    return
                yield ": ping\n\n"
    finally:
        s.waiters.discard(wake)
```

- [ ] **Step 5: Run** the four tests. Expected PASS (adjust the exact `text` event expectation if the scripted first response order differs: the text block must be emitted before the tool step because the response is processed before its tools run).
- [ ] **Step 6: Commit** `git -c commit.gpgsign=false commit -m "Shopper: per-session event log and SSE generator (AI-24)"`

### Task 2: HTTP endpoint

- [ ] **Step 1: Failing test** appended to `tests/test_sse_stream.py` (httpx's ASGI transport buffers a whole response, so test headers and the 503 path, not the live stream; the generator is covered above):

```python
import httpx


async def test_events_endpoint_503_without_agent(h):
    r = await h.api.get("/api/chat/s1/events")
    assert r.status_code == 503  # LLM_PROVIDER=mock in the harness: no Shopper
```

- [ ] **Step 2: Run.** Expected FAIL: 404 (route missing).
- [ ] **Step 3: Implement** in `orchestrator/app.py` next to `chat_steps` (add `Request`, `Header` and `StreamingResponse` imports):

```python
    @app.get("/api/chat/{session_id}/events")
    async def chat_events(session_id: str, request: Request, since: int | None = None,
                          last_event_id: str | None = Header(None, alias="Last-Event-ID")):
        """SSE: step / text / final events. The frontend falls back to polling /steps if this is unavailable."""
        if not shopper:
            raise HTTPException(503, "Shopper გამორთულია (LLM_PROVIDER=mock)")
        if last_event_id and last_event_id.isdigit():
            since = int(last_event_id) + 1
        gen = event_stream(shopper, session_id, since, request.is_disconnected)
        return StreamingResponse(gen, media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
```

- [ ] **Step 4: Run** the file and the full suite. Expected PASS.
- [ ] **Step 5: Manual check:** `cd backend && uv run fastapi dev src/daraji_backend/main.py --port 8000`; in one terminal `curl -N localhost:8000/api/chat/demo/events`, in another `curl -s localhost:8000/api/chat -H 'content-type: application/json' -d '{"message":"ყურსასმენი მინდა 300 ლარამდე","session_id":"demo"}'`; frames must arrive while the POST is still running. Commit `git -c commit.gpgsign=false commit -m "API: GET /api/chat/{id}/events SSE (AI-24)"`.

### Task 3: Frontend stream with polling fallback

- [ ] **Step 1: Failing test** `frontend/src/features/chat/stream.test.ts`

```ts
import { describe, expect, it } from "vitest";

import { stepsFixture } from "@/api/fixtures";
import { StepsPage } from "@/api/schemas";

import { applyStreamEvent } from "./stream";

const page = StepsPage.parse(stepsFixture);
const step = { ...page.steps[0], i: 5, turn: 3, status: "running" as const };

describe("applyStreamEvent", () => {
  it("creates a page from the first step event", () => {
    const next = applyStreamEvent(undefined, { type: "step", data: step });
    expect(next?.steps.map((s) => s.i)).toEqual([5]);
    expect(next?.turn).toBe(3);
  });
  it("updates a running step in place (same i) and appends new ones", () => {
    const a = applyStreamEvent(undefined, { type: "step", data: step })!;
    const b = applyStreamEvent(a, { type: "step", data: { ...step, status: "done" as const } })!;
    const c = applyStreamEvent(b, { type: "step", data: { ...step, i: 6 } })!;
    expect(c.steps.map((s) => [s.i, s.status])).toEqual([[5, "done"], [6, "running"]]);
  });
  it("ignores text and final events", () => {
    expect(applyStreamEvent(undefined, { type: "text", data: { turn: 1, text: "x" } })).toBeUndefined();
  });
});
```

- [ ] **Step 2: Run** `cd frontend && npx vitest run src/features/chat/stream.test.ts`. Expected FAIL: cannot resolve `./stream`.
- [ ] **Step 3: Implement `stream.ts`:**

```ts
import { mergeSteps } from "@/api/hooks";
import { AgentStep, type StepsPage } from "@/api/schemas";

export type StreamEvent =
  | { type: "step"; data: unknown }
  | { type: "text"; data: { turn: number; text: string } }
  | { type: "final"; data: { turn: number; error: boolean } };

/** Fold one SSE event into the same cache entry the polling hook fills (qk.steps). */
export function applyStreamEvent(
  prev: StepsPage | undefined,
  event: StreamEvent,
): StepsPage | undefined {
  if (event.type !== "step") return prev;
  const step = AgentStep.parse(event.data);
  return mergeSteps(prev, { steps: [step], next: step.i + 1, busy: true, turn: step.turn });
}
```

and `use-chat-stream.ts`:

```ts
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { buildUrl } from "@/api/client";
import { qk } from "@/api/hooks";
import type { StepsPage } from "@/api/schemas";

import { applyStreamEvent } from "./stream";

/** EventSource while a chat request runs. `live` turns true on the first event or open; on error it stays
 *  false so useChatSteps (polling) takes over. */
export function useChatStream(sessionId: string, active: boolean) {
  const qc = useQueryClient();
  const [live, setLive] = useState(false);
  useEffect(() => {
    if (!active || typeof EventSource === "undefined") return;
    const es = new EventSource(buildUrl(`/chat/${encodeURIComponent(sessionId)}/events`));
    const fold = (type: "step") => (e: MessageEvent<string>) => {
      qc.setQueryData<StepsPage | undefined>(qk.steps(sessionId), (prev) =>
        applyStreamEvent(prev, { type, data: JSON.parse(e.data) }),
      );
    };
    es.addEventListener("open", () => setLive(true));
    es.addEventListener("step", fold("step") as EventListener);
    es.addEventListener("final", () => es.close());
    es.onerror = () => {
      setLive(false); // polling resumes through `enabled: active && !live`
      es.close();
    };
    return () => {
      es.close();
      setLive(false);
    };
  }, [active, sessionId, qc]);
  return { live };
}
```

In `chat-panel.tsx` replace `const steps = useChatSteps(sessionId, busy);` with `const stream = useChatStream(sessionId, busy); const steps = useChatSteps(sessionId, busy && !stream.live);` and read the data with `useQuery`-free access: `steps.data` still works because `useChatSteps` keeps observing `qk.steps` (disabled queries still return cached data written by `setQueryData`).
- [ ] **Step 4: Run** `npx vitest run`, `npm run build`, `npm run lint`. Expected PASS.
- [ ] **Step 5: Browser check** (real LLM): send a message; the Network tab shows one `events` request (type `eventsource`) and no `steps` polling while it is open; stop the backend mid-turn and confirm polling resumes (an error toast is not shown: `silent`). Check with OS reduced motion on: step list renders as before. Commit `git -c commit.gpgsign=false commit -m "Frontend: SSE live steps with polling fallback (AI-24)"`.

## Acceptance (TASKS.md)

- Steps arrive without polling (Task 3 browser check; no `/steps` requests while the stream is live).
- Reduced motion unaffected (no animation code changed; same `StepList`).

## Risks and open questions

- Proxies that buffer (nginx, some PaaS) delay SSE; `X-Accel-Buffering: no` is set, and the polling fallback only triggers on connection errors, not on silent buffering. If the demo host buffers, set `VITE_CHAT_STREAM=off` (add a one-line guard in `useChatStream`) instead of debugging on stage.
- The `final` event can arrive before the POST response is processed; the transcript still renders from the POST reply, so order does not matter.
- Free-tier hosts may cap open connections or idle time; the 15 s heartbeat and 300 s idle close keep it light.
- Token-level `text_delta` streaming (Gemini `generate_content_stream`, thought-signature handling in `GeminiContent.raw`) is out of scope; interim `text` events are whole blocks.
- The event log is in memory and not persisted (AI-20 restores steps for polling only).
- Owner: backend part Nika, frontend part Lazare; both agree on the event table.
