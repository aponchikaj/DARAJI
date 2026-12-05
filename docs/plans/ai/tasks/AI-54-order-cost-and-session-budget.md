# AI-54 Per-order LLM cost and session budget Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Note: another agent is implementing AI-49 and AI-54 right now; reconcile `shopper.py` and `app.py` edits.

**Goal:** Answer "what did this order cost in LLM calls?" with one endpoint, and stop a looping or manipulated agent when a session passes `SESSION_BUDGET_USD`, with an audit entry `budget_exceeded`.

**Architecture:** Builds on AI-49. (1) Cost endpoint: `GET /api/orders/{order_id}/cost` in `orchestrator/app.py` next to `/api/orders/{order_id}/bundle`, reading `DB.llm_cost(order_id)` (new, `SELECT purpose, count(*), sum(tokens_in), sum(tokens_out), sum(cost_usd) FROM llm_calls WHERE order_id = %s GROUP BY purpose`). Shopper calls are linked to the order by `DB.link_llm_calls(session_id, order_id)` (AI-49, called in `Shopper._t_request_purchase`), inspector calls carry `order_id` through `llm_context`. (2) Budget: `Shopper._chat` keeps `Session.spend_usd` (new dataclass field in `agent/shopper.py:Session`), adds the cost of each call from `llm.last_usage()` (AI-49) after `await self.llm.chat(...)`, and when `spend_usd > SESSION_BUDGET_USD` stops the loop before the next call: writes `audit.append(None, "shopper", "budget_exceeded", {"session":..., "spent_usd":..., "limit_usd":...})`, appends a `{"type": "budget_exceeded"}` event and returns a Georgian reply. No DB read inside the loop.

**Tech Stack:** FastAPI route, psycopg via `DB`, existing audit log.

**Spec:** TASKS.md AI-54 (depends AI-49); `04-evals-observability-and-vision.md` OBS-03.

## Global Constraints

- LLM never moves money; stopping the loop only withholds more model calls. A budget stop never cancels, captures or releases anything; an order already created keeps following settlement rules.
- No schema change here (uses AI-49's table; no new migration). No `contracts.py` / `settlement.py` change; the endpoint returns a plain dict, not a new contract model (frontend types follow later by agreement with Nika/Jaba).
- `llm_calls` never stores prompt text; the endpoint returns only counts and USD.
- Add `SESSION_BUDGET_USD` (and `ORDER_BUDGET_USD` for inspection retries only if time allows) to `config.py` and `backend/.env.example` in the same commit. Default `0` = off.
- Unknown price means cost `null`: it counts as 0 for the budget, and `/api/health` reports `budget_active` false when `SESSION_BUDGET_USD > 0` but no price table is configured, so nobody believes a cap exists when it does not.

## Interfaces

- Consumes: `llm.last_usage()` (dict with `cost_usd` or None), `llm_calls` table, `Settings.SESSION_BUDGET_USD`.
- Produces: `GET /api/orders/{order_id}/cost` -> `{"order_id": "ORD-1001", "calls": 9, "tokens_in": 8123, "tokens_out": 640, "cost_usd": 0.0042, "priced": true, "by_purpose": {"shopper": {...}, "inspector": {...}}}`; audit action `budget_exceeded`; chat event `{"type": "budget_exceeded"}` (frontend `EventCard` needs a case; Lazare's F05 plan has a switch on `type`).

## Spec problems found

1. A session can contain several orders and calls made before any order exists (search, mandate) have no `order_id`; AI-49 links them to the first order of the session only. The endpoint therefore also returns `session_calls` for transparency; per-order cost is "calls tagged with the order plus the pre-order shopper calls of its session".
2. Without prices the cost is unknowable; the spec acceptance "returns total" must say "total in USD when prices are configured, token totals always".

---

### Task 1: DB query and endpoint

**Files:** Modify `backend/src/daraji_backend/orchestrator/db.py`, `backend/src/daraji_backend/orchestrator/app.py`. Test `backend/tests/test_order_cost.py`.

- [ ] **Step 1: Failing test** (harness `h`; insert rows through `add_llm_call`):

```python
async def test_cost_endpoint_sums_rows_for_the_order(h):
    order = await h.held()
    db = h.service.db
    base = dict(purpose="inspector", session_id=None, order_id=order.order_id, provider="gemini", model="m", prompt_sha="a" * 12,
                tokens_in=1000, tokens_out=100, tokens_cached=0, tokens_thought=0, latency_ms=50, finish_reason="STOP", error_kind=None, ok=True)
    db.add_llm_call(base | {"cost_usd": 0.001})
    db.add_llm_call(base | {"purpose": "shopper", "cost_usd": 0.002})
    r = await h.api.get(f"/api/orders/{order.order_id}/cost")
    assert r.status_code == 200
    body = r.json()
    assert body["calls"] == 2 and body["tokens_in"] == 2000 and round(body["cost_usd"], 6) == 0.003 and body["priced"] is True
    assert set(body["by_purpose"]) == {"inspector", "shopper"}

async def test_cost_endpoint_unknown_order_is_404(h):
    assert (await h.api.get("/api/orders/ORD-NOPE/cost")).status_code == 404

async def test_unpriced_calls_report_tokens_only(h):
    order = await h.held()
    h.service.db.add_llm_call(dict(purpose="shopper", session_id=None, order_id=order.order_id, provider="gemini", model="m", prompt_sha=None,
        tokens_in=10, tokens_out=1, tokens_cached=None, tokens_thought=None, latency_ms=5, finish_reason=None, error_kind=None, ok=True, cost_usd=None))
    body = (await h.api.get(f"/api/orders/{order.order_id}/cost")).json()
    assert body["cost_usd"] is None and body["priced"] is False and body["tokens_in"] == 10
```

- [ ] **Step 2:** `cd backend && uv run pytest tests/test_order_cost.py -q` -> FAIL (404 route / missing method).
- [ ] **Step 3:** Implement `DB.llm_cost(order_id) -> dict` (group by purpose; `priced = all(cost_usd is not null)` and rows > 0), route `@app.get("/api/orders/{order_id}/cost")` raising `HTTPException(404)` when `service.db.get_order(order_id)` is None (same style as the existing order routes via `service._order`; use `ServiceError("შეკვეთა ვერ მოიძებნა", 404)`).
- [ ] **Step 4:** PASS; commit `git -c commit.gpgsign=false commit -m "API: per-order LLM cost endpoint from llm_calls"`.

### Task 2: Session budget in the loop

**Files:** Modify `backend/src/daraji_backend/agent/shopper.py`, `backend/src/daraji_backend/config.py`, `backend/.env.example`, `backend/src/daraji_backend/orchestrator/app.py` (health). Test `backend/tests/test_session_budget.py`.

- [ ] **Step 1: Failing test** with `ScriptedLLM`, `msg`, `tool` copied from `tests/test_shopper.py` (import them: `from tests.test_shopper import ScriptedLLM, msg, tool`), patching `last_usage` so each model call reports a cost:

```python
from types import SimpleNamespace as NS
from daraji_backend.agent.shopper import Shopper
from tests.test_shopper import ScriptedLLM, msg, tool

def searches(n):
    return [msg(tool("search_products", query=f"ყურსასმენი {i}")) for i in range(n)] + [msg(NS(type="text", text="მზადაა"), stop="end_turn")]

async def test_budget_stops_the_loop_and_audits(h, monkeypatch):
    h.service.s.SESSION_BUDGET_USD = 1.0
    monkeypatch.setattr("daraji_backend.agent.shopper.last_usage", lambda: {"cost_usd": 0.6})
    llm = ScriptedLLM(searches(6))
    out = await Shopper(h.service, llm).chat("s-budget", "ყურსასმენი მინდა")
    assert any(e["type"] == "budget_exceeded" for e in out["events"])
    audits = [e for e in h.service.audit.entries() if e["action"] == "budget_exceeded"]
    assert len(audits) == 1 and audits[0]["detail"]["session"] == "s-budget" and audits[0]["detail"]["limit_usd"] == 1.0
    assert len(llm.steps) == 5            # stopped after 2 model calls (0.6 + 0.6 >= 1.0), the rest never ran
    assert h.service.db.list_orders() == []   # no money moved

async def test_budget_zero_is_off(h, monkeypatch):
    monkeypatch.setattr("daraji_backend.agent.shopper.last_usage", lambda: {"cost_usd": 99})
    llm = ScriptedLLM(searches(2))
    out = await Shopper(h.service, llm).chat("s-nobudget", "ყურსასმენი მინდა")
    assert not any(e["type"] == "budget_exceeded" for e in out["events"])
    assert not [e for e in h.service.audit.entries() if e["action"] == "budget_exceeded"]
```

- [ ] **Step 2:** Run -> FAIL.
- [ ] **Step 3:** Implement: `SESSION_BUDGET_USD: float = Field(0, ge=0)` in `Settings`; in `_chat`, after a successful `self.llm.chat`: `s.spend_usd += float((last_usage() or {}).get("cost_usd") or 0)`; at the top of each loop iteration `if budget and s.spend_usd >= budget: audit + event + reply "ბიუჯეტი ამოიწურა..."; break`. The audit detail has no prompt text. `Session.spend_usd: float = 0.0` resets never (a session is the budgeted unit; document that a new `session_id` is a new budget, a limit of honesty not security: the money path is guarded by Policy regardless).
- [ ] **Step 4:** `/api/health`: add `"budget_active": bool(s.SESSION_BUDGET_USD and s.LLM_PRICES_JSON)`.
- [ ] **Step 5:** `.env.example`: `SESSION_BUDGET_USD=0  # 0 = off; USD per chat session, needs LLM_PRICES_JSON`. Run `cd backend && uv run ruff check . && uv run pytest -q` -> PASS. Commit `git -c commit.gpgsign=false commit -m "Shopper: session LLM budget with audited stop"`.

### Task 3: Live check

- [ ] **Step 1:** With a real key and prices set, run a chat purchase, then `curl localhost:8000/api/orders/<id>/cost`; compare `calls` with `select count(*) from llm_calls where order_id = '<id>'` in Studio.
- [ ] **Step 2:** Set `SESSION_BUDGET_USD=0.0001`, repeat: the reply says the budget ran out, `/api/audit` shows `budget_exceeded`.

## Acceptance criteria

- [ ] Endpoint returns the total (USD when priced, tokens always) for a demo order.
- [ ] Budget stop audited once per stopped turn; no money state changed by it.
- [ ] `budget_active` honest in `/api/health`; tests green; ruff clean.

## Risks

- Cost per call is known only after the call: the loop can overshoot by one call. Accept and say so.
- Frontend: unknown event type `budget_exceeded` must not crash `EventCard`; ask Lazare to add a default branch (F05 Task 2 step 3) before merging.
- Hosted price changes silently make cost wrong: the table is config, dated in `.env.example`.

## Owner notes

Backend change in Nika's folder; coordinate with the AI-49 implementer (`last_usage()` signature). One frontend follow-up (event card), not in this plan's scope.
