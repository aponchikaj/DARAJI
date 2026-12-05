# AI-68 Chat history and reset API Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** After a page reload the UI shows the conversation again from the server, and a "new chat" button clears the server session and the UI transcript.

**Architecture:** `Session` (`agent/shopper.py`) keeps `messages` (provider-shaped, includes tool results with spotlighted merchant text) and `events` (only the current turn: `_chat` resets `s.events = []`). Neither is a safe or complete UI history. Add `Session.history: list[dict]` appended at the end of each turn by `Shopper._chat`: user `{turn, role: "user", text}` and agent `{turn, role: "agent", text, events, error?}`. Events are the typed UI events already produced for the UI (`mandate_draft`, `comparison`, `out_of_stock`, `decision`, `loop_limit`, `budget_exceeded`), so no tool internals and no raw merchant text leave the server. Routes in `orchestrator/app.py`: `GET /api/chat/{session_id}` and `POST /api/chat/{session_id}/reset` (409 while busy, audit `chat_reset`, clears `usage` counters via `usage.forget_session`). AI-20 (`agent/session_store.py`) persists sessions: its `dump/load` must include `history` (one extra key) so a restart keeps it. Frontend: `api.chatHistory`, `api.chatReset`, hooks `useChatHistory(sessionId)` and `useChatReset()`, hydration in `features/chat/chat-panel.tsx`, transcript store in `store/ui.ts` (`turns`, persisted).

**Tech Stack:** FastAPI path routes, pytest-asyncio with `ScriptedLLM`/stub shopper, Zod, TanStack Query, shadcn `Button` + `AlertDialog` (or `Dialog`).

**Spec:** tasks.json AI-68 (depends AI-20). F05 plan: transcript lives in the persisted UI store (R5).

## Global Constraints

- History carries only typed events and the agent's own final text. Never `messages`, tool args/results, `Session.marker`, checkout JWTs or `approval_url`.
- Mock mode (`shopper is None`): both routes 503 like the other chat routes.
- Reset never touches orders, mandates or audit rows (append-only); it forgets the conversation only. Reset of a busy session -> 409 `{"error": "აგენტი მუშაობს; დაელოდე პასუხს"}`.
- Frontend: shadcn first, tokens, Zod, i18n ka+en, build + lint + tests. Reconcile rule: the server replaces local turns only when it has at least as many turns; an empty or shorter server history (restart without AI-20, TTL eviction) never wipes the local transcript.

## Files

- Modify: `backend/src/daraji_backend/agent/shopper.py` (`Session.history`, `_chat`, `history()`, `reset()`), `orchestrator/app.py`
- Create: `backend/tests/test_chat_history.py`
- Modify: `frontend/src/api/schemas.ts`, `endpoints.ts`, `hooks.ts`, `fixtures.ts`, `frontend/src/features/chat/transcript.ts` (+ test), `chat-panel.tsx`, `i18n/ka.ts`, `en.ts`

## Interfaces

- Produces: `GET /api/chat/{id}` -> `{session_id, busy, turns: [{turn: int, role: "user"|"agent", text: str, events: ChatEvent[], error?: bool}]}`; `POST /api/chat/{id}/reset` -> `{reset: true}`.
- Produces: `Shopper.history(session_id) -> list[dict]`, `Shopper.reset(session_id) -> bool` (False when busy).
- Produces (frontend): `mergeHistory(local: Turn[], server: ChatHistory): Turn[]`.

---

### Task 1: Backend failing tests

- [ ] **Step 1: `backend/tests/test_chat_history.py`**

```python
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
    c, _ = api
    await c.post("/api/chat", json={"session_id": "s1", "message": "გამარჯობა"})
    await c.post("/api/chat", json={"session_id": "s1", "message": "hello"})
    body = (await c.get("/api/chat/s1")).json()
    assert [(t["turn"], t["role"]) for t in body["turns"]] == [(1, "user"), (1, "agent"), (2, "user"), (2, "agent")]
    assert body["turns"][1]["text"] == "პასუხი" and body["turns"][0]["text"] == "გამარჯობა"
    assert set(body["turns"][1]) <= {"turn", "role", "text", "events", "error"}
    assert "messages" not in body and "marker" not in str(body)


async def test_unknown_session_is_an_empty_history_not_an_error(api):
    c, _ = api
    r = await c.get("/api/chat/never-seen")
    assert r.status_code == 200 and r.json()["turns"] == []


async def test_reset_clears_session_and_audits_without_touching_the_chain(api, h):
    c, shopper = api
    await c.post("/api/chat", json={"session_id": "s2", "message": "hi"})
    r = await c.post("/api/chat/s2/reset")
    assert r.status_code == 200 and r.json() == {"reset": True}
    assert (await c.get("/api/chat/s2")).json()["turns"] == []
    assert "s2" not in shopper.sessions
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
```

- [ ] **Step 2:** `cd backend && uv run pytest -q tests/test_chat_history.py 2>&1 | tail -n 12` -> FAIL (404 routes).

### Task 2: Backend implementation

- [ ] **Step 1: `shopper.py`.** `Session.history: list[dict] = field(default_factory=list)`. In `chat()`, after the `busy` check and `s.turn += 1`, nothing changes; in `_chat` wrap the result:

```python
    async def _chat(self, s: Session, session_id: str, user_text: str) -> dict:
        s.events = []
        start_len = len(s.messages)
        s.messages.append({"role": "user", "content": user_text})
        max_steps = self.service.s.AGENT_MAX_STEPS
        budget = self.service.s.SESSION_BUDGET_USD
        with usage.llm_context(session_id=session_id, purpose="shopper", prompt_sha=self.prompt_sha):
            out = await self._loop(s, session_id, start_len, max_steps, budget)
        s.history.append({"turn": s.turn, "role": "user", "text": user_text})
        entry = {"turn": s.turn, "role": "agent", "text": out.get("reply", ""), "events": list(out.get("events", []))}
        if out.get("error"):
            entry["error"] = True
        s.history.append(entry)
        del s.history[:-200]  # bounded
        return out
```

Add:

```python
    def history(self, session_id: str) -> dict:
        s = self.sessions.get(session_id)
        return {"session_id": session_id, "busy": bool(s and s.busy), "turns": list(s.history) if s else []}

    def reset(self, session_id: str) -> bool:
        s = self.sessions.get(session_id)
        if s and s.busy:
            return False
        self.sessions.pop(session_id, None)
        usage.forget_session(session_id)
        return True
```

(`history` must not create a session: it reads `self.sessions.get`, not `self.session()`, so a poll of an unknown id adds nothing to memory. `Shopper.session()` is used by `steps_since`; AI-63's pattern limits ids.)

- [ ] **Step 2: `app.py`.**

```python
    @app.get("/api/chat/{session_id}")
    async def chat_history(session_id: str = Path(pattern=SESSION_ID_PATTERN)):
        """AI-68: typed UI history of one session (no tool internals, no merchant raw text)."""
        if not shopper:
            raise HTTPException(503, "Shopper გამორთულია (LLM_PROVIDER=mock)")
        return shopper.history(session_id)

    @app.post("/api/chat/{session_id}/reset")
    async def chat_reset(session_id: str = Path(pattern=SESSION_ID_PATTERN)):
        if not shopper:
            raise HTTPException(503, "Shopper გამორთულია (LLM_PROVIDER=mock)")
        if not shopper.reset(session_id):
            return JSONResponse({"error": "აგენტი მუშაობს; დაელოდე პასუხს"}, status_code=409)
        service.audit.append(None, "human", "chat_reset", {"session": session_id})
        return {"reset": True}
```

Route order: define `GET /api/chat/{session_id}` after `/steps` is fine (different path depth).
- [ ] **Step 3:** tests pass; full suite; ruff. Commit `Backend: chat history and reset routes (AI-68)`.

### Task 3: Frontend, failing test first

- [ ] **Step 1: `transcript.test.ts`**

```ts
import { ChatHistory } from "@/api/schemas";
import { mergeHistory } from "./transcript";

const server = ChatHistory.parse({
  session_id: "s", busy: false,
  turns: [
    { turn: 1, role: "user", text: "hi", events: [] },
    { turn: 1, role: "agent", text: "ok", events: [] },
  ],
});

it("takes the server transcript when it has at least as many turns", () => {
  expect(mergeHistory([], server).map((t) => t.role)).toEqual(["user", "agent"]);
});
it("never wipes local turns when the server has fewer", () => {
  const local = addAgent(addUser(addAgent(addUser([], "a"), ChatReply.parse({ reply: "b", events: [] })), "c"), ChatReply.parse({ reply: "d", events: [] }));
  expect(mergeHistory(local, server)).toBe(local);
  expect(mergeHistory(local, ChatHistory.parse({ session_id: "s", busy: false, turns: [] }))).toBe(local);
});
```

- [ ] **Step 2:** FAIL. **Step 3:** `schemas.ts`:

```ts
export const ChatHistoryTurn = z.object({
  turn: z.number().int(), role: z.enum(["user", "agent"]),
  text: capped(MAX_TEXT.reply), events: z.array(ChatEvent).default([]), error: z.boolean().optional(),
});
export const ChatHistory = z.object({ session_id: z.string(), busy: z.boolean(), turns: z.array(ChatHistoryTurn) });
export type ChatHistory = z.infer<typeof ChatHistory>;
```

`transcript.ts`: `mergeHistory(local, server)` returns `local` when `server.turns.length < local.length`, else maps server turns to `Turn` (new ids, `steps: []`). `endpoints.ts`: `chatHistory: (id) => request(\`/chat/${id(sessionId)}\`, ChatHistory)`, `chatReset: (id) => request(\`/chat/${...}/reset\`, z.object({ reset: z.boolean() }), { method: "POST" })`. Hooks: `useChatHistory(sessionId)` (`retry: false`, `staleTime: Infinity`, errors ignored: 503 in mock mode), `useChatReset()` clearing `useUi.setTurns([])` and the query cache on success.
- [ ] **Step 4:** `ChatPanel`: on mount, once per `sessionId`, when `useChatHistory` resolves call `setTurns((t) => mergeHistory(t, data))`. Add a "New chat" ghost `Button` (lucide `MessageSquarePlus`, keys `chat.newChat`, `chat.newChatConfirm`) with a confirm dialog; disabled while `busy`/pending. i18n ka + en.
- [ ] **Step 5: Verify** in the browser with `LLM_PROVIDER=gemini`: send two messages, reload -> transcript identical; "New chat" -> empty on both sides (`curl localhost:8000/api/chat/<id>` shows `turns: []`). `npm run build && npm run lint && npm test`. Commit `Frontend: hydrate chat from the server and new-chat button (AI-68)`.

## Acceptance

- Reload shows the conversation; reset clears server and UI state; busy reset is refused; no internals or raw merchant text in history; chain stays valid.

## Risks

- Events can be large (`comparison` carries all items): history is capped to 200 entries and the UI already caps text with `capped()`.
- Without AI-20, a backend restart empties server history: `mergeHistory` keeps the local transcript, so the user sees the old turns but the agent has forgotten them. Show a small note when `server.turns` is empty and local is not ("the agent restarted; context was lost") once AI-20 is not yet merged.
- Two tabs share one `sessionId` (store synced via `storage` event): reset in one tab clears the other tab's transcript through the same event; acceptable.

## Owner notes

Fullstack, Lazare. Hard dependency for "survives restart" is AI-20; the plan works without it for reloads.
