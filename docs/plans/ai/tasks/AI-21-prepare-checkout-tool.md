# AI-21 prepare_checkout: one tool for reserve + checkout Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The happy path loses one agent step and one ordering mistake: a single `prepare_checkout(merchant_id, product_id)` reserves the product (the only real stock check) and creates the merchant-signed checkout; an `OUT_OF_STOCK` still reaches the model, the UI event and the audit log exactly as before, so the fake-stock scenario still switches merchant.

**Architecture:** In `agent/shopper.py` the model has two tools, `reserve` (handler `Shopper._t_reserve`: calls `service.merchant_call(merchant_id, "reserve", ...)`, appends an `out_of_stock` event and a `reserve_failed` audit entry on `OUT_OF_STOCK`) and `create_checkout` (handler `_t_create_checkout`: merchant call, decodes the JWT claims, stores `s.checkouts[checkout_id] = {merchant_id, jwt, total}`, returns trimmed claims). The new tool is a third handler that awaits the first two in order and merges the result. The two old handlers become private helpers (`_reserve`, `_create_checkout`) and leave `TOOLS`, because `Shopper._run_tool` dispatches any `_t_<name>` attribute, so leaving the old names in place would keep them callable by a hallucinating model. Policy, the pre-purchase check and `request_purchase` do not change: the agent still has no payment tool.

**Tech Stack:** Python 3.11, pytest-asyncio with the `h` harness and `ScriptedLLM` from `tests/test_shopper.py`.

**Spec:** TASKS.md AI-21 (ARCH-09, depends on AI-15, done); `docs/research/ai-agent/01-agent-architecture-and-context.md` section 1 (tool consolidation).

## Global Constraints

- The LLM never moves money; `request_purchase(checkout_id)` stays the only purchase tool and Policy P1-P10 decides. `prepare_checkout` creates no payment.
- Merchant free text stays quarantined: the new result carries typed fields only (`checkout_id, total, delivery_by, items, reservation_id, expires_at`).
- Tool descriptions keep the five-part format (what / when / prerequisite / returns / errors, English identifiers; `PROMPT_SHA` changes automatically).
- Another agent is implementing this task now; this plan documents the intended design. Reconcile with `git log` before starting.
- `cd backend && uv run ruff check . && uv run pytest -q` (DB tests need `supabase start`) and `cd frontend && npm run build && npm run lint && npx vitest run` before each commit; Georgian strings Mkhedruli.

## Files

- Modify: `backend/src/daraji_backend/agent/shopper.py` (`SYSTEM` workflow steps 4-5, `TOOLS`, `step_label`, handlers)
- Modify tests that name the old tools: `backend/tests/test_agent_context.py` (lines ~74, 171, 189), `backend/tests/test_review_fixes.py` (~278-292, patches `_t_create_checkout`), `backend/tests/evals/cases/04-ka-fake-stock-switch.yaml`, `05-en-fake-stock-switch.yaml`, `13-ka-failover-groq-mid-loop.yaml` (`must_call`), `backend/tests/evals/test_graders_offline.py` (scripted flows at lines ~71, 134, 154)
- Create: `backend/tests/test_prepare_checkout.py`
- Frontend: no code change needed (step labels arrive as `label_ka` / `result_ka` from the backend; `tool` is `z.string()`); optionally rename the fixture tool names in `frontend/src/api/fixtures.ts` (line ~193) and `frontend/src/api/hooks.test.ts` (line ~42) for consistency.

**Interfaces**
- Produces: tool `prepare_checkout(merchant_id: enum MERCHANTS, product_id: str)` returning `{ok: true, checkout_id, total, delivery_by, items, reservation_id, expires_at}` or `{ok: false, error, ...}`; `Shopper._reserve`, `Shopper._create_checkout`, `Shopper._t_prepare_checkout`.
- Consumes: existing `service.merchant_call`, `s.checkouts`, `s.events`, `service.audit`.

---

### Task 1: Failing tests

- [ ] **Step 1: Create `backend/tests/test_prepare_checkout.py`**

```python
"""AI-21: reserve + create_checkout in one tool; fake stock still switches merchant; old tools are gone."""

from __future__ import annotations

import json
from datetime import date, timedelta
from types import SimpleNamespace as NS

from daraji_backend.agent.shopper import TOOLS, Shopper
from tests.test_shopper import ScriptedLLM, msg, tool


async def draft_and_sign(h, shopper):
    deadline = (date.today() + timedelta(days=5)).isoformat()
    shopper.llm.steps = [
        msg(tool("propose_mandate", max_amount=300, categories=["headphones"], deadline=deadline,
                 require_cashback=False, description_ka="ყურსასმენი 300 ლარამდე")),
        msg(NS(type="text", text="დაადასტურე"), stop="end_turn"),
    ]
    out = await shopper.chat("s1", "ყურსასმენი მინდა, 300 ლარამდე")
    h.service.confirm_mandate(out["events"][0]["mandate_id"])
    shopper.llm.seen_results.clear()  # indices below count tool results of the purchase turn only


def purchase_from_checkout(llm_):
    res = json.loads(llm_.seen_results[-1][0]["content"])
    return msg(tool("request_purchase", checkout_id=res["checkout_id"]))


async def test_happy_path_is_one_step_shorter(h):
    shopper = Shopper(h.service, ScriptedLLM([]))
    await draft_and_sign(h, shopper)
    shopper.llm.steps = [
        msg(tool("search_products", query="უსადენო ყურსასმენი", max_price=300)),
        msg(tool("prepare_checkout", merchant_id="merchant_a", product_id="A-101")),
        purchase_from_checkout,
        msg(NS(type="text", text="ვიყიდე"), stop="end_turn"),
    ]
    out = await shopper.chat("s1", "მოძებნე და იყიდე")
    assert [s["tool"] for s in out["steps"]] == ["search_products", "prepare_checkout", "request_purchase"]
    decision = next(e for e in out["events"] if e["type"] == "decision")
    assert decision["outcome"] == "ALLOW"
    result = json.loads(shopper.llm.seen_results[1][0]["content"])
    assert {"checkout_id", "total", "delivery_by", "items", "reservation_id"} <= set(result)


async def test_fake_stock_still_switches_merchant(h):
    shopper = Shopper(h.service, ScriptedLLM([]))
    await draft_and_sign(h, shopper)
    shopper.llm.steps = [
        msg(tool("search_products", query="უსადენო ყურსასმენი", max_price=300)),
        msg(tool("prepare_checkout", merchant_id="merchant_b", product_id="B-104")),
        msg(tool("prepare_checkout", merchant_id="merchant_a", product_id="A-101")),
        purchase_from_checkout,
        msg(NS(type="text", text="B-ს მარაგი არ ჰქონდა; A-ში ვიყიდე."), stop="end_turn"),
    ]
    out = await shopper.chat("s1", "მოძებნე და იყიდე")
    assert any(e["type"] == "out_of_stock" for e in out["events"])
    assert any(e["action"] == "reserve_failed" for e in h.service.audit.entries())
    first = json.loads(shopper.llm.seen_results[1][0]["content"])
    assert first["ok"] is False and first["error"] == "OUT_OF_STOCK"
    assert next(e for e in out["events"] if e["type"] == "decision")["outcome"] == "ALLOW"


async def test_checkout_failure_after_a_reservation_keeps_the_reservation_id(h):
    shopper = Shopper(h.service, ScriptedLLM([]))
    await draft_and_sign(h, shopper)

    async def expired(s, merchant_id, reservation_id):
        return {"ok": False, "error": "RESERVATION_EXPIRED"}

    shopper._create_checkout = expired
    res = await shopper._run_tool(shopper.session("s1"), "prepare_checkout",
                                  {"merchant_id": "merchant_a", "product_id": "A-101"})
    assert res["ok"] is False and res["stage"] == "create_checkout" and res["reservation_id"]


async def test_old_tools_are_not_callable_by_the_model(h):
    shopper = Shopper(h.service, ScriptedLLM([]))
    assert {t["name"] for t in TOOLS}.isdisjoint({"reserve", "create_checkout"}) and "prepare_checkout" in {
        t["name"] for t in TOOLS}
    res = await shopper._run_tool(shopper.session("s1"), "reserve", {"merchant_id": "merchant_a", "product_id": "A-101"})
    assert res["ok"] is False
```

- [ ] **Step 2: Run** `cd backend && uv run pytest -q tests/test_prepare_checkout.py`. Expected FAIL: tool name `prepare_checkout` unknown (`ასეთი tool არ არსებობს`), `AttributeError: _create_checkout`.

### Task 2: Implement in `shopper.py`

- [ ] **Step 1: Handlers.** Rename `_t_reserve` to `_reserve` and `_t_create_checkout` to `_create_checkout` (bodies unchanged: the `out_of_stock` event, the `reserve_failed` audit entry and the `s.checkouts` write stay in them). Add:

```python
    async def _t_prepare_checkout(self, s: Session, merchant_id: str, product_id: str) -> dict:
        """reserve (the only real stock check), then the merchant-signed checkout: one agent step."""
        res = await self._reserve(s, merchant_id, product_id)
        if not res.get("ok"):
            return res  # OUT_OF_STOCK keeps its shape, so the prompt rule and step_label stay valid
        out = await self._create_checkout(s, merchant_id, res["reservation_id"])
        if not out.get("ok"):
            return {**out, "stage": "create_checkout", "reservation_id": res["reservation_id"],
                    "hint": "ჯავშანი არსებობს; სცადე იგივე prepare_checkout თავიდან ან აირჩიე სხვა ვარიანტი"}
        return {**out, "reservation_id": res["reservation_id"], "expires_at": res.get("expires_at")}
```

- [ ] **Step 2: TOOLS.** Delete the `reserve` and `create_checkout` entries and add (same schema style, `additionalProperties: False`):

```python
    {
        "name": "prepare_checkout",
        "description": (
            "Reserves one unit (the only real stock check) and creates the merchant-signed checkout in one step. "
            "When: after you chose a product and the mandate exists. Prerequisite: propose_mandate was called. "
            "Returns: {ok, checkout_id, total, delivery_by, items, reservation_id, expires_at}. "
            "Errors: OUT_OF_STOCK -> the merchant lied about stock: tell the user and call prepare_checkout for the "
            "best alternative at the other merchant within the same mandate; stage=create_checkout -> retry once."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"merchant_id": {"type": "string", "enum": MERCHANTS}, "product_id": {"type": "string"}},
            "required": ["merchant_id", "product_id"],
            "additionalProperties": False,
        },
    },
```

- [ ] **Step 3: Prompt.** In `SYSTEM` merge workflow steps 4 and 5 (read lines ~52-53 of the current file first): step 4 becomes "არჩეულს ჯავშნი და checkout-ს ქმნი ერთ ნაბიჯში (prepare_checkout). OUT_OF_STOCK ნიშნავს, რომ მაღაზია მარაგზე იტყუება: უთხარი და სცადე მეორე მაღაზია იმავე მანდატით."; step 5 becomes "ითხოვ ყიდვას (request_purchase). Policy-ის პასუხს ... მოკლედ აუხსნი." (rest of the sentence unchanged). Keep the rules section untouched.
- [ ] **Step 4: Labels.** In `step_label` replace the `reserve` and `create_checkout` branches with one `prepare_checkout` branch: running `f"ვჯავშნი {args.get('product_id')}-ს და ვითხოვ ხელმოწერილ checkout-ს ({m})"`; `err == "OUT_OF_STOCK"` -> `f"მარაგი არ არის: {m} საიტზე სხვას წერს"`; other error -> `f"ვერ მომზადდა: {err}"`; success -> `f"დაჯავშნილია, checkout მზადაა: {out.get('total')} ₾"`.
- [ ] **Step 5: Update the older tests** listed under Files: replace the scripted `reserve` + `create_checkout` pairs by one `prepare_checkout` call, `shopper._t_create_checkout = broken` by `shopper._create_checkout = broken` (the audit assertion `tool_error` still holds because `_run_tool` wraps the handler), and the YAML `must_call` lists by `prepare_checkout`. For `test_agent_context.py` line ~74-76 (masking history fixture) keep old names if the test only exercises message shapes.
- [ ] **Step 6: Run** `uv run pytest -q tests/test_prepare_checkout.py tests/test_shopper.py tests/test_agent_context.py tests/test_review_fixes.py tests/evals/test_graders_offline.py`. Expected PASS; then the full suite and `uv run ruff check .`.
- [ ] **Step 7: Commit** `git -c commit.gpgsign=false commit -m "Agent: prepare_checkout replaces reserve + create_checkout (AI-21)"`

### Task 3: Live check

- [ ] **Step 1:** With the real LLM run the fake-stock demo (merchant B `X200`) in the UI chat: steps show one `prepare_checkout` failure (red) then a success at merchant A; run `cd backend && uv run python -m scripts.check_llm` (tool calling still passes) and, when the golden set is runnable (`TRIALS=1 uv run pytest -m llm tests/evals`), cases 04, 05 and 13 pass with the new tool name.

## Acceptance (TASKS.md)

- Happy path one step shorter (`test_happy_path_is_one_step_shorter`: three steps instead of four).
- Fake-stock scenario still switches merchant (`test_fake_stock_still_switches_merchant`, plus golden cases 04/05).

## Risks and open questions

- Spec problem: "Update frontend step labels" needs no frontend change because labels are server-side (`label_ka`); only fixtures mention the old names.
- The eval cases and graders hard-code `reserve` / `create_checkout` in `must_call`; they must be updated in the same commit or the golden set fails (this plan lists them). AI-52 (failover evals) also references them.
- Removing two tools changes `PROMPT_SHA`; audit entries before and after are not comparable by hash (expected).
- A model trained on the old names might still emit `reserve`; `_run_tool` returns a Georgian "no such tool" error and the model self-corrects (covered by `test_old_tools_are_not_callable_by_the_model`).
- `app.py` `POST /api/purchase` calls the merchant directly (`merchant_call`), not the tool; unaffected.
- Owner: Nika's `backend/`; no contract, settlement or schema change.
