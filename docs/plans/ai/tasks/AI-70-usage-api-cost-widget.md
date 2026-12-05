# AI-70 Usage API and cost widget Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The numbers in `llm_calls` (calls, tokens, estimated cost, fallback rate, p95 latency) are readable over HTTP per provider/model/purpose and per chat session, and shown in a small widget on the audit page.

**Architecture:** `llm_calls` rows are written by `DB.insert_llm_call` (`orchestrator/db.py`, columns in `LLM_CALL_COLUMNS`, table from `supabase/migrations/20261205190000_llm_calls.sql`, `created_at timestamptz default now()`). Existing readers: `DB.llm_cost(order_id)` and `DB.session_cost(session_id)`; route `GET /api/orders/{order_id}/cost`. Add `DB.llm_usage(since)` (one aggregate query) and `DB.llm_session_cost(session_id)` (same shape as `llm_cost`). Routes in `orchestrator/app.py`: `GET /api/llm/usage?since=<ISO>` and `GET /api/chat/{session_id}/cost`. Frontend: `api.llmUsage`, `api.sessionCost`, `useLlmUsage`, widget `features/audit/usage-card.tsx` (find the audit page at `frontend/src/pages/audit-page.tsx`).

**Tech Stack:** psycopg 3 SQL (`percentile_cont`, `FILTER`), FastAPI query params, pytest (`h.service.db.insert_llm_call`), Zod, TanStack Query, shadcn `Card`/`Table`.

**Spec:** tasks.json AI-70 (depends AI-49, done). Prices are estimates from `agent/usage.py` `PRICES`: the UI says "estimated".

## Global Constraints

- No prompt text, images, tool arguments or keys in any response: `llm_calls` has none, and the SQL selects aggregates only.
- Read-only routes; open (like `/api/orders/{id}/cost`). `since` defaults to the last 24 h; invalid ISO -> 422.
- Cost is `NULL`-safe: models missing from `PRICES` count 0 cost and are flagged `cost_known: false` for the row.
- In mock mode the routes still work (they read the table); the session cost route needs no shopper.
- Georgian labels in i18n ka + en; build + lint + tests; ruff + pytest.

## Files

- Modify: `backend/src/daraji_backend/orchestrator/db.py`, `orchestrator/app.py`
- Create: `backend/tests/test_llm_usage_api.py`
- Modify: `frontend/src/api/schemas.ts`, `endpoints.ts`, `hooks.ts`, `fixtures.ts`, `frontend/src/pages/audit-page.tsx`, i18n files
- Create: `frontend/src/features/audit/usage-card.tsx`, `usage-format.ts`, `usage-format.test.ts`

## Interfaces

- `GET /api/llm/usage?since=` -> `{"since": iso, "rows": [{"provider","model","purpose","calls","ok_calls","tokens_in","tokens_out","cost_usd","cost_known","fallback_rate","error_rate","p95_ms"}], "totals": {"calls","cost_usd","fallback_rate"}}`.
- `GET /api/chat/{session_id}/cost` -> `{"session_id","calls","tokens_in","tokens_out","cost_usd"}` (same keys as the order cost plus the id).

---

### Task 1: Failing backend tests

- [ ] **Step 1: `backend/tests/test_llm_usage_api.py`**

```python
"""AI-70: aggregate llm_calls over HTTP; numbers must equal SQL over the same rows."""

from __future__ import annotations

import pytest


def row(**kw):
    base = {
        "provider": "gemini", "model": "gemini-3.5-flash-lite", "kind": "chat", "purpose": "shopper",
        "session_id": "s1", "order_id": None, "tokens_in": 1000, "tokens_out": 100, "tokens_cached": 0,
        "tokens_thought": 0, "latency_ms": 100, "finish_reason": "stop", "ok": True, "error_kind": None,
        "fallback": False, "prompt_sha": "abc", "cost_usd": 0.001,
    }
    return base | kw


@pytest.fixture
def seeded(h):
    db = h.service.db
    for ms in (100, 200, 300, 400):
        db.insert_llm_call(row(latency_ms=ms))
    db.insert_llm_call(row(provider="groq", model="openai/gpt-oss-120b", fallback=True, latency_ms=900, cost_usd=0.002))
    db.insert_llm_call(row(ok=False, error_kind="unavailable", latency_ms=50, cost_usd=None, tokens_in=None, tokens_out=None))
    db.insert_llm_call(row(session_id="s2", purpose="inspector", cost_usd=0.01))
    return db


async def test_usage_groups_by_provider_model_purpose(h, seeded):
    body = (await h.api.get("/api/llm/usage")).json()
    by = {(r["provider"], r["purpose"]): r for r in body["rows"]}
    g = by[("gemini", "shopper")]
    assert g["calls"] == 5 and g["ok_calls"] == 4
    assert g["cost_usd"] == pytest.approx(0.004)
    assert g["error_rate"] == pytest.approx(0.2)
    assert g["p95_ms"] >= 300
    assert by[("groq", "shopper")]["fallback_rate"] == 1.0
    assert body["totals"]["calls"] == 7
    assert body["totals"]["cost_usd"] == pytest.approx(0.004 + 0.002 + 0.01)


async def test_usage_matches_sql(h, seeded):
    conn = h.service.db.conn
    sql_calls, sql_cost = conn.execute("SELECT count(*), coalesce(sum(cost_usd),0) FROM llm_calls").fetchone()
    body = (await h.api.get("/api/llm/usage")).json()
    assert body["totals"]["calls"] == sql_calls
    assert body["totals"]["cost_usd"] == pytest.approx(float(sql_cost))


async def test_usage_exposes_no_text_fields(h, seeded):
    text = (await h.api.get("/api/llm/usage")).text
    for forbidden in ("prompt", "api_key", "session_id", "abc"):
        assert forbidden not in text.replace("prompt_sha", "")


async def test_since_filters_and_rejects_garbage(h, seeded):
    assert (await h.api.get("/api/llm/usage", params={"since": "2999-01-01T00:00:00Z"})).json()["totals"]["calls"] == 0
    assert (await h.api.get("/api/llm/usage", params={"since": "yesterday"})).status_code == 422


async def test_session_cost(h, seeded):
    body = (await h.api.get("/api/chat/s1/cost")).json()
    assert body["session_id"] == "s1" and body["calls"] == 6
    assert body["cost_usd"] == pytest.approx(0.006)
    assert (await h.api.get("/api/chat/unknown/cost")).json()["calls"] == 0
```

(`DB.conn` is a property that reconnects: `h.service.db.conn` works as in `db.llm_cost`. The `session_id` assertion in the no-text test asserts that ids are not leaked in the aggregate; rows are per provider/model/purpose.)

- [ ] **Step 2:** `cd backend && uv run pytest -q tests/test_llm_usage_api.py 2>&1 | tail -n 12` -> 404 failures.

### Task 2: Backend implementation

- [ ] **Step 1: `db.py`**

```python
    def llm_usage(self, since: datetime) -> list[dict]:
        """AI-70: llm_calls aggregated per provider/model/purpose since `since`. Counts and ids only."""
        with self.lock:
            rows = self.conn.execute(
                "SELECT provider, model, purpose, count(*), count(*) FILTER (WHERE ok), "
                "coalesce(sum(tokens_in),0), coalesce(sum(tokens_out),0), coalesce(sum(cost_usd),0), "
                "bool_and(cost_usd IS NOT NULL) FILTER (WHERE ok), "
                "avg((fallback)::int), avg((NOT ok)::int), "
                "coalesce(percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms), 0) "
                "FROM llm_calls WHERE created_at >= %s GROUP BY provider, model, purpose "
                "ORDER BY sum(cost_usd) DESC NULLS LAST, count(*) DESC",
                (since,),
            ).fetchall()
        return [
            {
                "provider": r[0], "model": r[1], "purpose": r[2], "calls": r[3], "ok_calls": r[4],
                "tokens_in": int(r[5]), "tokens_out": int(r[6]), "cost_usd": float(r[7]),
                "cost_known": bool(r[8]) if r[8] is not None else True,
                "fallback_rate": float(r[9]), "error_rate": float(r[10]), "p95_ms": int(r[11]),
            }
            for r in rows
        ]

    def llm_session_cost(self, session_id: str) -> dict:
        with self.lock:
            r = self.conn.execute(
                "SELECT count(*), coalesce(sum(tokens_in),0), coalesce(sum(tokens_out),0), coalesce(sum(cost_usd),0) "
                "FROM llm_calls WHERE session_id=%s", (session_id,),
            ).fetchone()
        return {"calls": r[0], "tokens_in": int(r[1]), "tokens_out": int(r[2]), "cost_usd": float(r[3])}
```

(`from datetime import datetime`; the existing file imports may need it.)
- [ ] **Step 2: `app.py`**

```python
    @app.get("/api/llm/usage", tags=["llm"])
    async def llm_usage(since: datetime | None = None):
        """AI-70: aggregated llm_calls (estimated cost from agent/usage.PRICES). Default window: last 24 h."""
        since = since or datetime.now(UTC) - timedelta(hours=24)
        rows = service.db.llm_usage(since)
        calls = sum(r["calls"] for r in rows)
        return {
            "since": since.isoformat(),
            "rows": rows,
            "totals": {
                "calls": calls,
                "cost_usd": round(sum(r["cost_usd"] for r in rows), 8),
                "fallback_rate": round(sum(r["fallback_rate"] * r["calls"] for r in rows) / calls, 4) if calls else 0.0,
            },
        }

    @app.get("/api/chat/{session_id}/cost", tags=["llm"])
    async def chat_cost(session_id: str = Path(pattern=SESSION_ID_PATTERN)):
        return {"session_id": session_id, **service.db.llm_session_cost(session_id)}
```

(imports: `from datetime import UTC, datetime, timedelta`; pydantic parses `since`; a bare date or garbage -> 422.) A naive datetime from the client compares as UTC in Postgres `timestamptz` only if the session TimeZone is UTC; normalise: `if since.tzinfo is None: since = since.replace(tzinfo=UTC)`.
- [ ] **Step 3:** fix test numbers if SQL types differ; all pass; full suite; ruff. Commit `Backend: LLM usage and session cost routes (AI-70)`.

### Task 3: Frontend

- [ ] **Step 1: failing test `usage-format.test.ts`**: `formatUsd(0.0004)` -> `"$0.0004"`, `formatUsd(1.2345)` -> `"$1.23"`, `formatPct(0.2)` -> `"20%"`, `formatMs(1234)` -> `"1.2 s"`, `formatMs(90)` -> `"90 ms"`. Implement in `usage-format.ts` (pure functions; `Intl.NumberFormat` with the active locale where useful).
- [ ] **Step 2:** Zod `LlmUsageRow`, `LlmUsage`, `SessionCost` with `z.number()` fields; fixtures; `api.llmUsage(since?)`, `api.sessionCost(id)`; hook `useLlmUsage()` (30 s refetch, `refetchIntervalInBackground: false`).
- [ ] **Step 3:** `usage-card.tsx`: shadcn `Card` + `Table` (provider/model, purpose, calls, tokens, est. cost, fallback %, error %, p95), a footer "estimated cost, prices from agent/usage.py" key `usage.estimate`; header total. Render on the audit page above the log, collapsed by default (`Collapsible` or `details`). i18n ka + en.
- [ ] **Step 4:** `npm run build && npm run lint && npm test`; in the browser compare totals with `psql ... select count(*), sum(cost_usd) from llm_calls`. Commit `Frontend: LLM usage card on the audit page (AI-70)`.

## Acceptance

- API numbers equal SQL over `llm_calls`; no prompt text or session ids in the aggregate; widget shows per-provider rows and the fallback rate.

## Risks

- `percentile_cont` over a large table: add `created_at` index if the table grows (`llm_calls (created_at)`); not needed for the demo. Migration would be a new step in `daraji_admin.schema_steps` (never ad-hoc DDL).
- After a demo reset the active schema changes: usage then covers the new schema only; say so in the widget footer.
- Cost is an estimate: Groq has no cached price; unknown models show `cost_known: false` and the widget marks them with a dash.

## Owner notes

Fullstack P1. Reuses AI-49/AI-54 work; does not change `usage.py`.
