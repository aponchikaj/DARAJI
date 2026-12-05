# AI-63 Chat input validation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A chat request with an oversize or empty message or a malformed session id is refused with 422 before it reaches the Shopper or any LLM call.

**Architecture:** `ChatIn` in `backend/src/daraji_backend/orchestrator/app.py` currently has `session_id: str = "demo"` and `message: str` with no limits. `chat()` passes both to `Shopper.chat` (`agent/shopper.py`), which uses `session_id` as a dict key (`Shopper.sessions`), in audit entries (`tool:<name>` detail) and in `usage.llm_context`. Pydantic validates before the route body runs, so validation also precedes the `shopper is None` 503 check. The steps route takes `session_id` as a raw path param; it gets the same pattern through `Path(pattern=...)`.

**Tech Stack:** FastAPI + pydantic v2 (`Field`, `field_validator`), pytest-asyncio with the `h` harness (`h.api` is an httpx client over the orchestrator ASGI app, shopper `None`).

**Spec:** `docs/research/ai-agent/tasks.json` AI-63; epic E7 in `docs/plans/ai/A07-api-and-backend.md`.

## Global Constraints

- The LLM never moves money; this task only narrows input. No payment code is touched.
- Georgian Mkhedruli user strings; code and commits English; ruff clean (`uv run ruff check . && uv run ruff format --check .`).
- The UI session id is `web-<8 hex>` (`frontend/src/store/ui.ts` `newSessionId`), the default is `demo`: both match the pattern, so no frontend change is needed.
- Limits are constants in `app.py` next to `MAX_PHOTO_BYTES`, not settings (YAGNI).

## Files

- Modify: `backend/src/daraji_backend/orchestrator/app.py` (`ChatIn`, `chat`, `chat_steps`)
- Create: `backend/tests/test_chat_api.py`
- Modify (later, AI-73): `frontend/src/api/schemas.ts` needs nothing; the 422 text already flows through `errorMessage()`.

## Interfaces

- Produces: `MAX_CHAT_CHARS = 2000`, `SESSION_ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"`; `ChatIn.message` is stripped and 1..2000 chars; 422 body `{"detail": [{"msg": "Value error, <ka text>", ...}]}`.
- Consumes: nothing new.

---

### Task 1: Failing tests

- [ ] **Step 1: Create `backend/tests/test_chat_api.py`**

```python
"""AI-63: chat input is bounded before any LLM call."""

from __future__ import annotations

import pytest

BAD_SESSIONS = ["", "a b", "x" * 65, "../etc", "სესია", "a/b", "a;b"]


async def test_oversize_message_is_422_before_the_shopper(h):
    r = await h.api.post("/api/chat", json={"session_id": "s1", "message": "ა" * 2001})
    assert r.status_code == 422, r.text


async def test_max_size_message_passes_validation(h):
    # shopper is None in the harness: a valid request reaches the handler and gets 503 (mock LLM)
    r = await h.api.post("/api/chat", json={"session_id": "s1", "message": "x" * 2000})
    assert r.status_code == 503


@pytest.mark.parametrize("message", ["", "   ", "\n\t "])
async def test_empty_or_blank_message_is_422_with_georgian_text(h, message):
    r = await h.api.post("/api/chat", json={"session_id": "s1", "message": message})
    assert r.status_code == 422
    assert "შეტყობინება" in r.text


@pytest.mark.parametrize("sid", BAD_SESSIONS)
async def test_bad_session_id_is_422(h, sid):
    r = await h.api.post("/api/chat", json={"session_id": sid, "message": "hi"})
    assert r.status_code == 422, sid


@pytest.mark.parametrize("sid", ["demo", "web-1a2b3c4d", "A_b-9", "x" * 64])
@pytest.mark.parametrize("message", ["ყურსასმენი 300 ლარამდე", "wireless headphones under 300"])
async def test_valid_ka_en_requests_reach_the_handler(h, sid, message):
    r = await h.api.post("/api/chat", json={"session_id": sid, "message": message, "lang": "en"})
    assert r.status_code == 503  # mock mode: past validation


async def test_steps_route_checks_the_session_id(h):
    assert (await h.api.get("/api/chat/bad id/steps")).status_code == 422
    assert (await h.api.get("/api/chat/" + "x" * 65 + "/steps")).status_code == 422
    assert (await h.api.get("/api/chat/demo/steps")).status_code == 503


async def test_message_is_stripped(h):
    from daraji_backend.orchestrator.app import ChatIn

    assert ChatIn(message="  hi  ").message == "hi"
```

- [ ] **Step 2: Run, expect failures**

Run: `cd backend && uv run pytest -q tests/test_chat_api.py 2>&1 | tail -n 20`
Expected: oversize, empty, bad-session and steps tests FAIL (all currently return 503); `test_max_size_message_passes_validation` passes.

### Task 2: Implement

- [ ] **Step 1: Edit `app.py`**

Imports: `from fastapi import FastAPI, File, Form, HTTPException, Path, Request, UploadFile` and `from pydantic import BaseModel, Field, field_validator`. Constants below `PHOTO_TYPES`:

```python
MAX_CHAT_CHARS = 2000
SESSION_ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"
```

Replace `ChatIn`:

```python
class ChatIn(BaseModel):
    session_id: str = Field("demo", pattern=SESSION_ID_PATTERN)
    message: str = Field(max_length=MAX_CHAT_CHARS * 2)  # hard cap before strip; the exact rule is below
    lang: Literal["ka", "en"] = "ka"  # UI language; the agent answers in the message's language, this is the fallback

    @field_validator("message")
    @classmethod
    def _message_size(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("შეტყობინება ცარიელია")
        if len(v) > MAX_CHAT_CHARS:
            raise ValueError(f"შეტყობინება ძალიან გრძელია (მაქსიმუმ {MAX_CHAT_CHARS} სიმბოლო)")
        return v
```

Steps route:

```python
    @app.get("/api/chat/{session_id}/steps")
    async def chat_steps(session_id: str = Path(pattern=SESSION_ID_PATTERN), since: int = 0):
```

- [ ] **Step 2: Run tests**

Run: `cd backend && uv run pytest -q tests/test_chat_api.py 2>&1 | tail -n 10`
Expected: all pass. Then `uv run pytest -q 2>&1 | tail -n 5` (existing chat and shopper tests unchanged) and `uv run ruff check . && uv run ruff format --check .`.

- [ ] **Step 3: Commit**

```bash
git add backend/src/daraji_backend/orchestrator/app.py backend/tests/test_chat_api.py
git -c commit.gpgsign=false commit -m "Backend: validate chat message length and session id (AI-63)"
```

## Acceptance

- Oversize message -> 422 and the Shopper is never called (test uses `shopper=None`, so a 422 proves validation ran first).
- Bad session id -> 422 on `POST /api/chat` and `GET /api/chat/{id}/steps`.
- Blank message -> 422 with a Georgian message; valid `ka`/`en` messages pass.
- Existing `test_shopper.py` and frontend flows (`web-xxxxxxxx`, `demo`) unchanged.

## Risks

- `Value error, ` prefix: pydantic prepends it to `ValueError` text in `msg`. `errorMessage()` shows it verbatim; if that looks ugly, strip the prefix in a `RequestValidationError` handler (not part of this task).
- A 2000-char Georgian message is about 6 KB in UTF-8: fine. `Field(max_length=4000)` on the raw string only guards against megabyte bodies before the strip.
- Persisted UI sessions from older builds could hold ids outside the pattern: none exist, ids have always been `web-*`.

## Owner notes

Backend change in Nika's folder, tiny; tell Nika when merging. Do first: AI-66 and AI-68 build on the same `ChatIn`.
