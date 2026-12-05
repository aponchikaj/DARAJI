# AI-64 Chat error contract Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** When the LLM fails, the chat reply says what kind of failure it was and whether trying again helps, and the UI shows a retry button only when it does.

**Architecture:** `Shopper._loop` in `backend/src/daraji_backend/agent/shopper.py` catches `LLMError` and returns `{"reply": "აგენტი დროებით მიუწვდომელია: <msg>", "events": ..., "error": True}`. `LLMError` (`agent/llm.py`) already has `.kind` (`unavailable | refused | truncated | invalid | auth`) and `.retryable` (true only for `unavailable`). `FallbackLLM` raises the backup's error when both providers are down, so "both down" arrives as `unavailable`, retryable. Frontend: `ChatReply` in `frontend/src/api/schemas.ts`, `Turn` + `addAgent` in `frontend/src/features/chat/transcript.ts`, retry UI in `features/chat/chat-panel.tsx`, strings in `i18n/ka.ts` + `en.ts`.

**Tech Stack:** pytest-asyncio with a scripted LLM (pattern in `backend/tests/test_shopper.py`), Zod 4, vitest, shadcn `Button`/`Alert`.

**Spec:** tasks.json AI-64 (depends AI-01, done). Epic doc `A07-api-and-backend.md`.

## Global Constraints

- Backend: the Georgian `reply` text stays; fields are additive (old clients ignore them). ruff, pytest, no secrets in `exc` text (messages are already user-safe Georgian).
- Frontend: shadcn first, Tailwind tokens (no raw hex), Zod at the boundary, i18n ka+en same keys (`dict.test.ts` enforces), `npm run build && npm run lint && npm test`.
- The busy reply (`busy: true`) is a soft notice, not an error toast (F05): it gets `retryable: true` but no `error_kind`.
- A retry re-sends the last user message through `useChat`; it never replays tool calls.

## Files

- Modify: `backend/src/daraji_backend/agent/shopper.py` (`chat` busy branch, `_loop` except branch)
- Create: `backend/tests/test_chat_error_contract.py`
- Modify: `frontend/src/api/schemas.ts`, `frontend/src/api/fixtures.ts`, `frontend/src/features/chat/transcript.ts`, `transcript.test.ts`, `chat-panel.tsx`, `frontend/src/i18n/ka.ts`, `en.ts`

## Interfaces

- Produces (backend): chat reply on LLM failure `{reply, events, error: true, error_kind: ErrorKind, retryable: bool}`; busy reply adds `retryable: true`.
- Produces (frontend): `ErrorKind` enum, `Turn.errorKind?`, `Turn.retryable?`, `canRetry(turns): string | null` (text of the last user turn when the last turn is a retryable error).

---

### Task 1: Backend, failing test first

- [ ] **Step 1: Create `backend/tests/test_chat_error_contract.py`**

```python
"""AI-64: a failed LLM call tells the UI what happened and whether a retry helps."""

from __future__ import annotations

import pytest

from daraji_backend.agent.llm import LLMAuth, LLMError, LLMInvalid, LLMRefused, LLMUnavailable
from daraji_backend.agent.shopper import Shopper


class RaisingLLM:
    provider, model = "gemini", "m"

    def __init__(self, exc: LLMError):
        self.exc = exc

    async def chat(self, *, system, messages, tools):
        raise self.exc


@pytest.mark.parametrize(
    ("exc", "kind", "retryable"),
    [
        (LLMUnavailable("ბევრი მოთხოვნაა"), "unavailable", True),
        (LLMRefused("უარი"), "refused", False),
        (LLMInvalid("არასწორი პასუხი"), "invalid", False),
        (LLMAuth("გასაღები"), "auth", False),
    ],
)
async def test_llm_failure_carries_kind_and_retryable(h, exc, kind, retryable):
    out = await Shopper(h.service, RaisingLLM(exc)).chat("s1", "ყურსასმენი")
    assert out["error"] is True
    assert out["error_kind"] == kind and out["retryable"] is retryable
    assert out["reply"].startswith("აგენტი დროებით მიუწვდომელია")


async def test_busy_reply_is_retryable_without_kind(h):
    shopper = Shopper(h.service, RaisingLLM(LLMUnavailable("x")))
    shopper.session("s2").busy = True
    out = await shopper.chat("s2", "hi")
    assert out["busy"] is True and out["retryable"] is True and "error_kind" not in out


async def test_history_is_rolled_back_after_a_failure(h):
    shopper = Shopper(h.service, RaisingLLM(LLMUnavailable("x")))
    await shopper.chat("s3", "hi")
    assert shopper.session("s3").messages == []
```

(Subclasses as defined at the top of `agent/llm.py`; `LLMError("..", kind="auth")` is equivalent.)

- [ ] **Step 2:** Run `cd backend && uv run pytest -q tests/test_chat_error_contract.py 2>&1 | tail -n 15`. Expected: FAIL (`KeyError: 'error_kind'`).

### Task 2: Backend implementation

- [ ] **Step 1:** In `_loop` replace the `except LLMError as exc:` return:

```python
            except LLMError as exc:
                del s.messages[start_len:]  # keep the history consistent
                return {
                    "reply": f"აგენტი დროებით მიუწვდომელია: {exc}",
                    "events": s.events,
                    "error": True,
                    "error_kind": exc.kind,
                    "retryable": exc.retryable,
                }
```

In `chat`, add `"retryable": True` to the busy dict.

- [ ] **Step 2:** Run the new tests, then `uv run pytest -q tests/test_shopper.py tests/test_agent_context.py` and `uv run ruff check .`. Commit: `git -c commit.gpgsign=false commit -am "Backend: error_kind and retryable in the chat reply (AI-64)"` (add the new test file).

### Task 3: Zod + transcript (failing test first)

- [ ] **Step 1: Extend `frontend/src/features/chat/transcript.test.ts`**

```ts
import { canRetry } from "./transcript";

it("offers a retry only after a retryable error", () => {
  const base = addUser([], "ყურსასმენი");
  const retry = addAgent(base, ChatReply.parse({ reply: "x", events: [], error: true, error_kind: "unavailable", retryable: true }));
  expect(canRetry(retry)).toBe("ყურსასმენი");
  const refused = addAgent(base, ChatReply.parse({ reply: "x", events: [], error: true, error_kind: "refused", retryable: false }));
  expect(canRetry(refused)).toBeNull();
  expect(canRetry(addAgent(base, ChatReply.parse({ reply: "ok", events: [] })))).toBeNull();
});

it("rejects an unknown error_kind at the boundary", () => {
  expect(() => ChatReply.parse({ reply: "x", events: [], error_kind: "weird" })).toThrow();
});
```

- [ ] **Step 2:** `cd frontend && npm test -- transcript 2>&1 | tail -n 15` -> FAIL.
- [ ] **Step 3: Implement.** `schemas.ts`: `export const ErrorKind = z.enum(["unavailable","refused","truncated","invalid","auth"]);` and in `ChatReply`: `error_kind: ErrorKind.nullish(), retryable: z.boolean().nullish(),`. `transcript.ts`: `Turn` gets `errorKind?: ErrorKind | null; retryable?: boolean | null;` copied in `addAgent`; add

```ts
export function canRetry(turns: Turn[]): string | null {
  const last = turns[turns.length - 1];
  if (!last || last.role !== "agent" || !last.error || !last.retryable) return null;
  for (let i = turns.length - 2; i >= 0; i--) if (turns[i].role === "user") return turns[i].text;
  return null;
}
```

- [ ] **Step 4:** Tests pass; commit `Frontend: chat error contract in Zod and transcript (AI-64)`.

### Task 4: Retry button and strings

- [ ] **Step 1:** i18n keys (both files): `chat.retry` ("ხელახლა ცდა" / "Try again"), `chat.errorUnavailable` ("მოდელი დროებით დაკავებულია, სცადე რამდენიმე წამში" / "The model is busy, try again in a few seconds"), `chat.errorRefused` ("მოდელმა მოთხოვნაზე უარი თქვა; შეცვალე ფორმულირება" / "The model declined; rephrase the request"), `chat.errorAuth` ("LLM გასაღები არასწორია; მიმართე ადმინისტრატორს" / "LLM key problem; contact the operator").
- [ ] **Step 2:** In `chat-panel.tsx`, below the last agent turn when `canRetry(turns)` returns text: `<Button variant="outline" size="sm" onClick={() => chat.mutate(text)} disabled={chat.isPending}>` with the `RefreshCw` icon from lucide-react; show the kind-specific hint from the keys above next to non-retryable errors (no button). Keep `aria-live="polite"` on the transcript.
- [ ] **Step 3: Verify**: `LLM_PROVIDER=gemini LLM_FAULT_INJECT=429` with no backup shows the button; a refusal shows only the hint. Run `npm run build && npm run lint && npm test 2>&1 | tail -n 15`.
- [ ] **Step 4:** Commit `Frontend: retry button for retryable chat errors (AI-64)`.

## Acceptance

- Unavailable error: reply has `error_kind: "unavailable"`, `retryable: true`, UI shows a retry button; refusal/auth/invalid: no button, hint text.
- Zod rejects unknown kinds; build, lint, vitest, ruff, pytest green.

## Risks

- `truncated` is not retryable under `LLMError.retryable`, but a retry with a shorter question may work: the UI treats it like `invalid` (hint only). Do not widen `retryable` in `llm.py`; it also drives the backup switch.
- Fallback when `useChat` fails at the network level (`onError` in `hooks.ts`): reply has no kind; set `retryable: true` there (one-line change in `addAgent` call) so a dropped connection also offers a retry.

## Owner notes

Fullstack, Lazare. Land with AI-73 (schemas) in one frontend pass to avoid conflicting edits in `schemas.ts`.
