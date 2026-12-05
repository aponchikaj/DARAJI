# AI-49 llm_calls table: tokens, latency, cost, provider per call Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Note: another agent is implementing AI-49 and AI-54 right now; reconcile before coding. Files `llm.py`, `db.py`, `app.py` are shared hot spots.

**Goal:** One Postgres row per provider call (chat and json_from_images, including failed attempts) with tokens in/out/cached/thought, latency, finish reason, provider, model, prompt hash and the session/order it belongs to. Never prompt text, photos or keys.

**Architecture:** `agent/llm.py` has three providers (`LLM` Anthropic, `GeminiLLM`, `GroqLLM`) behind `FallbackLLM`. Each provider's `chat`/`json_from_images` already calls `_answered(self, model)` right after the raw response arrives; usage lives on that raw response (`response.usage` Anthropic, `response.usage_metadata` Gemini, `resp.usage` Groq), so extraction happens inside each provider method, not in `FallbackLLM` (it only gets a SimpleNamespace or a dict back). Plan: (1) provider methods call `_note_usage(...)` which sets a `ContextVar` `_LAST_USAGE` (same pattern as `_LAST_CALL`, safe across concurrent sessions and the Inspector's `asyncio.gather` children); (2) a decorator `@metered("chat" | "json_from_images")` on the provider methods times the call, reads the usage var, and hands one dict to a module-level sink; (3) `llm.py` stays DB-free: `orchestrator/app.py:build_service` registers `db.add_llm_call` as the sink; (4) callers tag calls with `llm_context(purpose=..., session_id=..., order_id=..., prompt_sha=...)` (ContextVar, inherited by `gather` children). `FallbackLLM` is not decorated, so a primary failure plus backup answer yields two rows (the first with `ok=false, error_kind`), which is exactly the fallback story.

**Tech Stack:** psycopg 3 via `DB` (`orchestrator/db.py`), Supabase migration step, pytest with `pg_schema`.

**Spec:** TASKS.md AI-49; `04-evals-observability-and-vision.md` section 3 (table sketch).

## Global Constraints

- Schema only via `supabase/migrations/<ts>_llm_calls.sql` adding a step to `daraji_admin.schema_steps` (pattern: `20261205165436_lockdown.sql`); RLS on, nothing for `anon`/`authenticated`; no ad-hoc DDL in app code. Existing steps use 10, 20, 25, 30, 40, 50, 60: use **70**. `on conflict (step_no) do nothing` silently skips a clashing number, so check `ls supabase/migrations` and the other agents' branches first.
- Literal `%` inside DDL templates must be written `%%`; the schema placeholder is `%1$I`.
- The table never stores prompt text, system prompts, photos, tool arguments, API keys or provider response bodies. Only hashes, counts, enums, ids.
- `llm.py` must never fail a call because logging failed: sink errors are swallowed and logged.
- Not part of the audit chain (no per-call audit entries); no change to `contracts.py` or `settlement.py`.
- LLM never moves money: this is observability only.

## Interfaces

- Produces: `llm.set_usage_sink(fn)`, `llm.llm_context(**kw)` (context manager), `llm.last_usage() -> dict` (for AI-54 budgets), `DB.add_llm_call(row: dict)`, `DB.link_llm_calls(session_id, order_id)`, table `llm_calls`.
- Consumes: `prompt_sha` from `Shopper.prompt_sha` / `LLMInspector.prompt_sha`; price table from settings (`LLM_PRICES_JSON`).
- Row dict keys: `purpose, session_id, order_id, provider, model, prompt_sha, tokens_in, tokens_out, tokens_cached, tokens_thought, latency_ms, finish_reason, error_kind, ok, cost_usd`.

---

### Task 1: Migration and DB methods

**Files:** Create `supabase/migrations/20261206000100_llm_calls.sql`. Modify `backend/src/daraji_backend/orchestrator/db.py`. Test `backend/tests/test_llm_calls_db.py`.

- [ ] **Step 1: Failing test**

```python
import pytest
from daraji_backend.orchestrator.db import DB

@pytest.fixture
def db(pg_schema):
    d = DB(*pg_schema); yield d; d.close()

ROW = dict(purpose="shopper", session_id="s1", order_id=None, provider="gemini", model="m", prompt_sha="abc123abc123",
           tokens_in=10, tokens_out=5, tokens_cached=0, tokens_thought=2, latency_ms=120, finish_reason="STOP",
           error_kind=None, ok=True, cost_usd=None)

def test_add_and_link(db):
    db.add_llm_call(ROW)
    db.link_llm_calls("s1", "ORD-1")
    rows = db.conn.execute("SELECT order_id, tokens_in, ok FROM llm_calls").fetchall()
    assert rows == [("ORD-1", 10, True)]

def test_columns_hold_no_text_payload(db):
    cols = {r[0] for r in db.conn.execute("SELECT column_name FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='llm_calls'")}
    assert not ({"prompt", "text", "content", "messages", "response", "api_key"} & cols)
```

- [ ] **Step 2:** `cd backend && uv run pytest tests/test_llm_calls_db.py -q` -> FAIL (`undefined_table llm_calls`).
- [ ] **Step 3: Migration** (header comment, then):

```sql
insert into daraji_admin.schema_steps (step_no, name, ddl) values
(70, 'llm_calls', $ddl$
create table if not exists %1$I.llm_calls (
    id bigint generated always as identity primary key,
    ts timestamptz not null default now(),
    purpose text not null check (purpose in ('shopper', 'inspector', 'classifier', 'eval', 'other')),
    session_id text,
    order_id text,                -- no FK: a chat call exists before its order does
    provider text not null,
    model text not null,
    prompt_sha text check (prompt_sha is null or prompt_sha ~ '^[0-9a-f]{12}$'),
    tokens_in int, tokens_out int, tokens_cached int, tokens_thought int,
    latency_ms int not null check (latency_ms >= 0),
    finish_reason text,
    error_kind text check (error_kind is null or error_kind in ('unavailable','refused','truncated','invalid','auth')),
    ok boolean not null,
    cost_usd numeric(12, 6)
);
create index if not exists llm_calls_order on %1$I.llm_calls (order_id);
create index if not exists llm_calls_session on %1$I.llm_calls (session_id, ts);
alter table %1$I.llm_calls enable row level security;
do $do$
begin
    if exists (select 1 from pg_roles where rolname = 'anon') then
        revoke all on %1$I.llm_calls from anon, authenticated;
    end if;
end
$do$;
$ddl$)
on conflict (step_no) do nothing;

select daraji_admin.upgrade_all();
```

- [ ] **Step 4:** `db.py`: `add_llm_call(row)` = one `INSERT ... VALUES (%(purpose)s, ...)` under `self.lock`; `link_llm_calls(session_id, order_id)` = `UPDATE llm_calls SET order_id=%s WHERE session_id=%s AND order_id IS NULL`.
- [ ] **Step 5:** Apply: `supabase db reset` (repo root), then the test passes; `uv run pytest tests/test_db_security.py -q` also passes (it asserts RLS on every table in the schema, so llm_calls is covered automatically). Commit: `git -c commit.gpgsign=false commit -m "DB: llm_calls table (step 70) with RLS"`.

### Task 2: Metering in llm.py

**Files:** Modify `backend/src/daraji_backend/agent/llm.py`, `backend/src/daraji_backend/config.py`, `backend/.env.example`. Test `backend/tests/test_llm_usage.py`.

- [ ] **Step 1: Failing test** (reuse `gemini()` helper from `tests/test_llm_gemini.py` and a fake response with `usage_metadata`):

```python
from types import SimpleNamespace as NS
from daraji_backend.agent import llm as L
from tests.test_llm_gemini import gemini, candidate
from google.genai import types

async def test_gemini_chat_writes_one_row_without_prompt_text():
    rows = []
    L.set_usage_sink(rows.append)
    resp = NS(candidates=[candidate([types.Part(text="ok")])],
              usage_metadata=NS(prompt_token_count=100, candidates_token_count=20, cached_content_token_count=5, thoughts_token_count=7))
    llm, _ = gemini([resp])
    with L.llm_context(purpose="shopper", session_id="s1", prompt_sha="a" * 12):
        await llm.chat(system="SECRET-SYSTEM-TEXT", messages=[{"role": "user", "content": "SECRET-USER-TEXT"}], tools=[])
    L.set_usage_sink(None)
    (row,) = rows
    assert (row["tokens_in"], row["tokens_out"], row["tokens_cached"], row["tokens_thought"]) == (100, 20, 5, 7)
    assert row["provider"] == "gemini" and row["ok"] and row["session_id"] == "s1" and row["latency_ms"] >= 0
    assert "SECRET" not in repr(row)

async def test_failed_call_is_logged_with_error_kind():
    from tests.test_llm_gemini import api_error
    rows = []
    L.set_usage_sink(rows.append)
    llm, _ = gemini([api_error(503)], retries=0)
    with pytest.raises(L.LLMError):
        await llm.chat(system="s", messages=[{"role": "user", "content": "hi"}], tools=[])
    L.set_usage_sink(None)
    assert rows[0]["ok"] is False and rows[0]["error_kind"] == "unavailable" and rows[0]["tokens_in"] is None
```

(Add `import pytest` at the top of the test file.)

- [ ] **Step 2:** Run -> FAIL (`AttributeError: set_usage_sink`).
- [ ] **Step 3:** Implement in `llm.py`: `_SINK`, `set_usage_sink`, `_CTX = ContextVar("daraji_llm_ctx", default={})`, `llm_context` (context manager merging kwargs, resetting on exit), `_LAST_USAGE` ContextVar, `last_usage()`, `_note_usage(**kw)`, and `metered(op)` decorator: reset `_LAST_USAGE`, `t0 = time.perf_counter()`, await the method, on success build the row from `_LAST_USAGE` + `_LAST_CALL` provider/model + ctx, on `LLMError` build `ok=False, error_kind=exc.kind` with `self.provider`/`self.model`, then `try: _SINK and _SINK(row) except Exception: log.warning(...)` and re-raise. Per-provider usage mapping, each in the method that holds the raw response:
  - Gemini: `usage_metadata.prompt_token_count/candidates_token_count/cached_content_token_count/thoughts_token_count`; finish from `cand.finish_reason.name`. Field names verified in `.venv/.../google/genai/types.py` (UsageMetadata); re-check after upgrades.
  - Anthropic: `response.usage.input_tokens/output_tokens/cache_read_input_tokens`; `finish_reason = response.stop_reason`. (Total input = sum of the three input fields per Anthropic docs; store `input_tokens + cache_creation + cache_read` in `tokens_in`, `cache_read` in `tokens_cached`.)
  - Groq (OpenAI shape): `resp.usage.prompt_tokens/completion_tokens`; cached/thought = None unless present (verify against a live response, `scripts/check_llm.py --provider groq`).
- [ ] **Step 4:** Cost: `Settings.LLM_PRICES_JSON: str = ""` (JSON `{"<model>": {"in": usd_per_1M, "out": usd_per_1M, "cached": usd_per_1M}}`); `cost_usd = None` when the model is not in the table. Do not invent prices: read them from the provider pricing pages on the day and write the source URL and date next to the value in `.env.example`. Whether thought tokens bill as output is also read from the pricing page.
- [ ] **Step 5:** Run: `uv run pytest tests/test_llm_usage.py tests/test_llm_gemini.py tests/test_llm_groq.py tests/test_llm_errors.py -q` -> PASS (existing tests must stay green: the decorator must not change return values or exceptions).

### Task 3: Wire context and sink

**Files:** Modify `backend/src/daraji_backend/orchestrator/app.py` (`build_service`), `agent/shopper.py`, `agent/inspector.py`, `orchestrator/service.py`. Test `backend/tests/test_llm_calls_wiring.py`.

- [ ] **Step 1: Failing test** using the `h` harness and a real `GeminiLLM` over the fake client from `tests/test_llm_gemini.py`:

```python
import json
from types import SimpleNamespace as NS
from google.genai import types
from daraji_backend.agent import llm as L
from daraji_backend.agent.inspector import LLMInspector
from tests.test_llm_gemini import candidate, gemini
from tests.test_inspector_agreement import OK

def verdict_response():
    body = json.dumps(dict(OK, findings_ka=[], missing_evidence_ka=[]))
    return NS(candidates=[candidate([types.Part(text=body)])],
              usage_metadata=NS(prompt_token_count=900, candidates_token_count=60, cached_content_token_count=0, thoughts_token_count=0))

async def test_inspection_writes_one_row_per_sample_linked_to_the_order(h):
    llm, _ = gemini([verdict_response() for _ in range(3)])
    h.service.inspector = LLMInspector(llm, samples=3)
    L.set_usage_sink(h.service.db.add_llm_call)
    order = await h.held(); await h.service.demo_deliver(order.order_id)
    await h.service.submit_photos(order.order_id, [(b"jpg", "image/jpeg")])
    L.set_usage_sink(None)
    rows = h.service.db.conn.execute("SELECT purpose, provider, tokens_in, ok FROM llm_calls WHERE order_id = %s", (order.order_id,)).fetchall()
    assert rows == [("inspector", "gemini", 900, True)] * 3
```

- [ ] **Step 2:** Implement: `build_service` calls `set_usage_sink(db.add_llm_call)` (wrap in a lambda that logs failures). `LLMInspector._one` runs inside `llm_context(purpose="inspector", order_id=order.order_id, prompt_sha=self.prompt_sha)`; the context is set in `inspect()` before `asyncio.gather` so each sample task inherits it. `Shopper._chat` wraps `self.llm.chat` in `llm_context(purpose="shopper", session_id=session_id, prompt_sha=self.prompt_sha)`. The injection classifier call in `build_service` uses `purpose="classifier"`. After `service.request_purchase` returns in `Shopper._t_request_purchase` call `self.service.db.link_llm_calls(s.session_id, order.order_id)`.
- [ ] **Step 3:** Run the new test, then the whole suite: `cd backend && uv run ruff check . && uv run pytest -q` -> PASS.
- [ ] **Step 4:** Live check on a demo order (`LLM_PROVIDER=gemini`): run a chat purchase, then `select provider, model, purpose, tokens_in, tokens_out, latency_ms from llm_calls order by id` in Studio (`http://127.0.0.1:54323`) shows rows linked to the order; with `LLM_FORCE_FALLBACK=true` rows show `provider=groq`.
- [ ] **Step 5:** `.env.example`: add `LLM_PRICES_JSON=` with a comment. Commit: `git -c commit.gpgsign=false commit -m "LLM: per-call usage rows (tokens, latency, cost) in llm_calls"`.

## Acceptance criteria

- [ ] Row visible for a demo order (shopper and inspector rows both carry the order id).
- [ ] No prompt text stored (column test plus the `SECRET` repr test).
- [ ] DB tests pass including `test_db_security.py` (RLS) and `test_schema_install.py`.
- [ ] A failed primary and a backup answer produce two rows (one `ok=false`).

## Risks

- Anthropic/Groq usage fields were not live-verified in this plan; verify with `scripts/check_llm.py` and fix the mapping, tokens stay null rather than wrong.
- A session spanning several orders links its earlier calls to the first order only (`order_id IS NULL` guard); AI-54 also exposes a per-session sum.
- Synchronous psycopg writes happen on the event loop (same as audit appends); a row is ~1 ms locally, 30-80 ms on hosted Supabase: acceptable, but do not log inside `transaction()` blocks.
- Step number clash (see constraints) is silent.

## Owner notes

Touches Nika's `backend/`; coordinate with the agent implementing AI-54 (shares `shopper.py` and the `last_usage()` contract). Frontend untouched.
