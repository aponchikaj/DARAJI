# AI-20 Persist chat sessions in Postgres Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A backend restart keeps each chat's history, mandate link, open checkout ids (with their JWTs), last decision, language, spotlight marker and live-step log.

**Architecture:** `Shopper.sessions` (`agent/shopper.py`) is an in-memory `dict[str, Session]` filled by `Shopper.session()`. `Session.messages` holds Anthropic-shaped turns: plain-string user messages, assistant `content` = `GeminiContent` / `GroqContent` lists of `SimpleNamespace(type="text"|"tool_use")` (Gemini's raw `Content` rides along in `.raw`), and user tool-result lists of dicts. The plan stores a JSON "blocks" form of exactly that in a new `chat_sessions` table (one jsonb row per session, same pattern as `mandates` and `orders` in `orchestrator/db.py`), saves at the end of every `Shopper.chat`, and loads lazily the first time `session()` sees an unknown id. Provider `raw` is not stored, so a restored Gemini history is rebuilt from blocks by `to_gemini_contents`; completed turns only are restored (a half-finished tool round is cut off), which avoids replaying function calls without thought signatures.

**Tech Stack:** Postgres via psycopg 3 (`Jsonb`), Supabase migrations registered in `daraji_admin.schema_steps`, pytest with the `h` harness.

**Spec:** TASKS.md AI-20 (ARCH-08); `docs/research/ai-agent/01-agent-architecture-and-context.md` section 4 ("persist `Session` (messages as JSON, mandate_id, checkouts) to a `daraji.chat_sessions` table via the migration mechanism").

## Global Constraints

- Schema changes only as SQL in `supabase/migrations/` that add a row to `daraji_admin.schema_steps` and end with `select daraji_admin.upgrade_all();`; RLS on, nothing granted to `anon`/`authenticated`; the app never runs DDL (`install_schema` only).
- The frontend never talks to Supabase; no new endpoint is needed.
- Stored text contains tool results (typed fields and spotlighted merchant text inside markers): no keys, card data or TBC credentials are ever in them; checkout JWTs are stored because `request_purchase` needs them after a restart (they are merchant-signed, short-lived claims, not secrets).
- The LLM never moves money; restoring a session does not restore any permission: Policy still checks the mandate and checkout on `request_purchase`.
- `cd backend && uv run ruff check . && uv run pytest -q` (needs `supabase start`); Georgian strings Mkhedruli.

## Files

- Create: `supabase/migrations/20261205191000_chat_sessions.sql`, `backend/src/daraji_backend/agent/session_store.py`, `backend/tests/test_chat_sessions.py`
- Modify: `backend/src/daraji_backend/orchestrator/db.py` (two methods), `backend/src/daraji_backend/agent/shopper.py` (`session`, `chat`), `backend/src/daraji_backend/orchestrator/app.py` (clear sessions on demo reset), `backend/tests/test_schema_install.py` (`TABLES`), `backend/tests/test_db_security.py` (`APP_TABLES`)

**Interfaces**
- Produces: `session_store.blocks_to_json(content) -> str | list[dict]`, `session_store.blocks_from_json(role, data) -> str | list`, `session_store.dump(s: Session) -> dict`, `session_store.load(data: dict) -> Session`; `DB.save_chat_session(session_id: str, data: dict) -> None`, `DB.load_chat_session(session_id: str) -> dict | None`.
- Consumes: `Session` fields (`session_id, messages, mandate_id, checkouts, steps, turn, lang, marker, last_decision`); `agent.llm.GeminiContent` / `GroqContent` only through `provider` names.

---

### Task 1: Table and DB methods

- [ ] **Step 1: Failing tests.** In `tests/test_schema_install.py` add `"chat_sessions"` to `TABLES`; in `tests/test_db_security.py` add it to `APP_TABLES`. Create `tests/test_chat_sessions.py`:

```python
"""AI-20: chat sessions survive a restart."""

from __future__ import annotations

from daraji_backend.orchestrator.db import DB


def test_chat_session_roundtrip_and_upsert(pg_schema):
    db = DB(*pg_schema)
    assert db.load_chat_session("s1") is None
    db.save_chat_session("s1", {"messages": ["a"], "turn": 1})
    db.save_chat_session("s1", {"messages": ["a", "b"], "turn": 2})
    assert db.load_chat_session("s1") == {"messages": ["a", "b"], "turn": 2}
    db.close()
```

- [ ] **Step 2: Run** `cd backend && uv run pytest -q tests/test_chat_sessions.py tests/test_schema_install.py tests/test_db_security.py`. Expected FAIL (`AttributeError: save_chat_session`, and the table set differs).
- [ ] **Step 3: Migration** `supabase/migrations/20261205191000_chat_sessions.sql`. Step numbers 10-60 and 70 (`llm_calls`) are taken; run `grep -n "^(" supabase/migrations/*.sql` and use the next free number (80 here):

```sql
-- AI-20: chat sessions (messages as JSON blocks, mandate link, checkouts). Private like every app table.
insert into daraji_admin.schema_steps (step_no, name, ddl) values
(80, 'chat_sessions', $ddl$
create table if not exists %1$I.chat_sessions (
    session_id text primary key check (length(session_id) between 1 and 128),
    data jsonb not null check (jsonb_typeof(data) = 'object'),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
alter table %1$I.chat_sessions enable row level security;
do $do$
begin
    if exists (select 1 from pg_roles where rolname = 'anon') then
        revoke all on table %1$I.chat_sessions from anon, authenticated;
    end if;
end
$do$;
$ddl$)
on conflict (step_no) do nothing;

select daraji_admin.upgrade_all();
```

Then in `orchestrator/db.py` (same style as `save_mandate`):

```python
    # --- chat sessions (AI-20)
    def save_chat_session(self, session_id: str, data: dict) -> None:
        with self.lock:
            self.conn.execute(
                "INSERT INTO chat_sessions (session_id, data) VALUES (%s,%s) "
                "ON CONFLICT (session_id) DO UPDATE SET data=EXCLUDED.data, updated_at=now()",
                (session_id, Jsonb(data)),
            )

    def load_chat_session(self, session_id: str) -> dict | None:
        with self.lock:
            row = self.conn.execute("SELECT data FROM chat_sessions WHERE session_id=%s", (session_id,)).fetchone()
        return row[0] if row else None
```

- [ ] **Step 4: Apply and run.** `supabase db reset` (repo root), then the three test files. Expected PASS.
- [ ] **Step 5: Commit** `git -c commit.gpgsign=false commit -m "DB: chat_sessions table and accessors (AI-20)"`

### Task 2: Block serialization (provider-neutral)

- [ ] **Step 1: Failing tests** appended to `tests/test_chat_sessions.py`:

```python
import json
from types import SimpleNamespace as NS

from daraji_backend.agent.llm import GeminiContent
from daraji_backend.agent.shopper import Session
from daraji_backend.agent.session_store import dump, load


def _session():
    blocks = GeminiContent()
    blocks.raw = object()  # provider raw is never stored
    blocks += [NS(type="text", text="ვეძებ"), NS(type="tool_use", id="c1", name="search_products", input={"query": "q"})]
    s = Session("s1")
    s.messages = [
        {"role": "user", "content": "მინდა ყურსასმენი"},
        {"role": "assistant", "content": blocks},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "c1", "content": '{"ok": true}'}]},
        {"role": "assistant", "content": [NS(type="text", text="მზადაა")]},
    ]
    s.mandate_id, s.turn, s.lang = "MND-1001", 1, "ka"
    s.checkouts = {"CO-1": {"merchant_id": "merchant_a", "jwt": "j", "total": 129.0}}
    return s


def test_dump_is_json_and_load_restores_block_shapes():
    data = dump(_session())
    json.dumps(data)  # must be plain JSON
    s2 = load(data)
    assert s2.mandate_id == "MND-1001" and s2.checkouts["CO-1"]["jwt"] == "j" and s2.marker
    use = s2.messages[1]["content"][1]
    assert (use.type, use.id, use.name, use.input) == ("tool_use", "c1", "search_products", {"query": "q"})
    assert s2.messages[2]["content"][0]["tool_use_id"] == "c1"  # tool results stay dicts


def test_load_cuts_an_unfinished_tool_round():
    s = _session()
    s.messages.append({"role": "user", "content": "და?"})
    s.messages.append({"role": "assistant", "content": [NS(type="tool_use", id="c2", name="reserve", input={})]})
    assert [m["role"] for m in load(dump(s)).messages][-1] == "assistant"
    assert load(dump(s)).messages[-1]["content"][0].text == "მზადაა"  # back to the last completed turn
```

- [ ] **Step 2: Run.** Expected FAIL: `ModuleNotFoundError: daraji_backend.agent.session_store`.
- [ ] **Step 3: Implement `agent/session_store.py`:**

```python
"""Session <-> JSON for Postgres (AI-20). Blocks only, never provider raw objects (Gemini Content, thought signatures)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from daraji_backend.agent.shopper import Session


def _get(b: Any, key: str) -> Any:
    return b.get(key) if isinstance(b, dict) else getattr(b, key, None)


def _block_to_json(b: Any) -> dict:
    kind = _get(b, "type")
    if kind == "text":
        return {"type": "text", "text": _get(b, "text") or ""}
    if kind == "tool_use":
        return {"type": "tool_use", "id": _get(b, "id"), "name": _get(b, "name"), "input": dict(_get(b, "input") or {})}
    return dict(b) if isinstance(b, dict) else {"type": kind or "unknown"}  # tool_result dicts pass through


def _completed(messages: list[dict]) -> list[dict]:
    """Cut back to the last assistant message that has no tool_use: only finished turns are restored."""
    for i in range(len(messages) - 1, -1, -1):
        m = messages[i]
        if m["role"] == "assistant" and not isinstance(m["content"], str):
            if not any(_get(b, "type") == "tool_use" for b in m["content"]):
                return messages[: i + 1]
    return []


def dump(s: Session) -> dict:
    messages = _completed(s.messages)
    return {
        "messages": [
            {"role": m["role"], "content": m["content"] if isinstance(m["content"], str)
             else [_block_to_json(b) for b in m["content"]]}
            for m in messages
        ],
        "mandate_id": s.mandate_id, "checkouts": s.checkouts, "steps": s.steps, "turn": s.turn,
        "lang": s.lang, "marker": s.marker, "last_decision": s.last_decision,
    }


def load(data: dict) -> Session:
    s = Session(data.get("session_id", ""))
    for m in data.get("messages", []):
        c = m["content"]
        if m["role"] == "assistant" and not isinstance(c, str):
            c = [SimpleNamespace(**b) for b in c]  # attribute access like the live provider blocks
        s.messages.append({"role": m["role"], "content": c})
    for k in ("mandate_id", "checkouts", "steps", "turn", "lang", "marker", "last_decision"):
        if k in data:
            setattr(s, k, data[k])
    return s
```

(`dump` adds `"session_id": s.session_id` to the dict too.) Importing `Session` from `shopper` while `shopper` imports `session_store` would be circular: import `session_store` lazily inside `Shopper.session`, or move the `Session` dataclass above and import inside the functions; use the lazy import.
- [ ] **Step 4: Run** the two tests. Expected PASS.
- [ ] **Step 5: Commit** `git -c commit.gpgsign=false commit -m "Agent: JSON block serialization for chat sessions (AI-20)"`

### Task 3: Shopper saves and loads; restart scenario

- [ ] **Step 1: Failing test** appended to `tests/test_chat_sessions.py` (reuses `ScriptedLLM`, `msg`, `tool` from `tests/test_shopper.py`):

```python
from datetime import date, timedelta

from daraji_backend.agent.shopper import Shopper
from tests.test_shopper import ScriptedLLM, msg, tool


async def test_restart_keeps_history_mandate_and_checkouts(h):
    deadline = (date.today() + timedelta(days=5)).isoformat()
    llm = ScriptedLLM([
        msg(tool("propose_mandate", max_amount=300, categories=["headphones"], deadline=deadline,
                 require_cashback=False, description_ka="ყურსასმენი")),
        msg(NS(type="text", text="მანდატი მზადაა"), stop="end_turn"),
    ])
    out = await Shopper(h.service, llm).chat("s1", "ყურსასმენი მინდა 300 ლარამდე")
    h.service.confirm_mandate(out["events"][0]["mandate_id"])

    restarted = Shopper(h.service, ScriptedLLM([]))  # new process: empty in-memory sessions
    s = restarted.session("s1")
    assert s.mandate_id == out["mandate_id"] and s.turn == 1 and len(s.messages) == 4
    assert s.messages[1]["content"][0].type == "tool_use"
    assert restarted.session("other").messages == []  # unknown ids are still fresh sessions
```

- [ ] **Step 2: Run.** Expected FAIL: `assert None == 'MND-...'` (the new Shopper starts empty).
- [ ] **Step 3: Implement** in `Shopper`:

```python
    def session(self, session_id: str) -> Session:
        s = self.sessions.get(session_id)
        if s is None:
            from daraji_backend.agent import session_store

            data = self.service.db.load_chat_session(session_id)
            s = session_store.load(data) if data else Session(session_id)
            s.session_id = session_id
            self.sessions[session_id] = s
        return s

    def _persist(self, s: Session) -> None:
        from daraji_backend.agent import session_store

        try:
            self.service.db.save_chat_session(s.session_id, session_store.dump(s))
        except Exception as exc:  # noqa: BLE001 - a lost snapshot must not fail the chat turn
            self.service.audit.append(None, "shopper", "session_save_failed", {"error": type(exc).__name__})
```

In `chat`, call `self._persist(s)` inside the `finally` (after `s.busy = False`). In `app.py`'s `demo_reset` handler call `shopper.sessions.clear()` after `service.demo_reset()` when a shopper exists: reset switches to a fresh schema, and cached sessions would point at mandates that no longer exist there.
- [ ] **Step 4: Run** `uv run pytest -q tests/test_chat_sessions.py tests/test_shopper.py tests/test_agent_context.py`. Expected PASS; then the full suite.
- [ ] **Step 5: Live check (Gemini thought signatures).** With a real key: run one purchase turn, stop and restart the backend, send a follow-up ("რა ღირს?"). If Gemini answers, history replay without `raw` works. If it returns a 400 about thought signatures (documented requirement for function-call turns in Gemini 3; the exact rule for older turns is unverified, see https://ai.google.dev/gemini-api/docs/thought-signatures), change `_completed`/`load` to restore only the state (mandate, checkouts, last decision) plus the last user and assistant texts, and note the decision here.
- [ ] **Step 6: Commit** `git -c commit.gpgsign=false commit -m "Shopper: persist and restore chat sessions (AI-20)"`

## Acceptance (TASKS.md)

- Backend restart keeps history, mandate link and checkout ids (`test_restart_keeps_history_mandate_and_checkouts`, plus the live check in Step 5).

## Risks and open questions

- Gemini thought signatures (Step 5) may force a state-only restore; the unit tests still pass either way.
- Concurrency: two backend processes would each cache sessions; the demo runs one process, so last-writer-wins is accepted.
- Retention: rows are never deleted (demo reset creates a new schema, so old rows go with it). Add a cleanup only if a hosted DB fills up.
- Stored `steps` keep `GET /api/chat/{id}/steps` indexes (`i`) valid after a restart; `events` are per-turn and not stored.
- AI-25 (preferences) is a separate table; it needs the stable `session_id` this task keeps.
- Owner: Nika's `backend/` and `supabase/migrations/` (schema change: tell Jaba, both owners agree on step numbers).
