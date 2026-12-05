# AI-62 Cross-model second opinion for high-value captures Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Before the system auto-captures an order above the mandate's `auto_approve_limit`, a second vision model (different model, ideally different family) must also say "fine"; any disagreement or failure routes the order to HUMAN_REVIEW. The second opinion can only add scrutiny, never enable a capture.

**Architecture:** `agent/inspector.py:LLMInspector.inspect` returns one aggregated verdict (3-sample agreement, `degraded`/`fail_closed` for backup answers). New class `CrossCheckInspector` in the same file wraps a primary `LLMInspector` and a second `LLMInspector` (`samples=1`) and implements the same `inspect(order, photos) -> Verdict` plus `last_meta`. Rule: only when the primary verdict is "fine" (`match` + `none` + `clear`), the primary did not run degraded, and `order.total > limit_of(order)` (the mandate's `auto_approve_limit`, via `service.db.get_mandate(order.mandate_id).terms.auto_approve_limit`), call the second inspector. If the second verdict is not fine, or raises (`InvalidVerdict`, `LLMError`), set `last_meta["flags"]` to include `second_opinion_disagrees` / `second_opinion_unavailable`. `Daraji._inspect` merges `last_meta["flags"]` into `order.fraud_signals` (channel defined in **AI-60**; if AI-60 is not merged, add the same 4-line merge here), and `settlement.decide` already sends any fraud signal to `human_review` without edits. `settlement.py` and `contracts.py` stay unchanged. Wiring in `orchestrator/app.py:build_service`: when `INSPECTOR_SECOND_OPINION=true` and `INSPECTOR_SECOND_MODEL` is set, build the second `LLMInspector` from `make_llm(s.model_copy(update={"LLM_FALLBACK_PROVIDER": ""}), model=s.INSPECTOR_SECOND_MODEL)` (no Groq backup behind the second opinion, otherwise one outage could make both opinions come from the same backup model) and wrap the primary.

**Tech Stack:** existing `LLMInspector`, `make_llm`, pytest with fake LLMs; settings in `config.py`.

**Spec:** TASKS.md AI-62 (VIS-06; depends AI-08 live vision rehearsal and AI-57); `04-evals-observability-and-vision.md` section 2 recommendation 4.

## Global Constraints

- LLM never moves money; the second opinion only describes. Settlement table unchanged (Jaba reviews any change; none here). `contracts.py` unchanged.
- Fail closed: second model error or disagreement means HUMAN_REVIEW, not capture and not auto-release. A human can still capture or release via the console (`/api/orders/{id}/human`).
- Default off (`INSPECTOR_SECOND_OPINION=false`): no extra cost, no behavior change for the demo path unless enabled.
- The second model must be a verified vision-capable model. Do not guess ids: list available Gemini models with the SDK (`client.models.list()`, run via `scripts/check_llm.py` style script) and read the Groq vision model table in `docs/research/ai-agent/05-groq-fallback.md` (qwen3.8 is **preview**, max 3 images; with an AI-56 reference image plus photos the cap bites).
- No secrets in plans, logs or audit; audit stores provider/model names and verdict labels only.

## Interfaces

- Consumes: `LLMInspector.inspect`, `LLMInspector.last_meta` (`degraded`, `agreement`, `provider`, `model`), `order.total`, mandate terms, AI-60's `last_meta["flags"]` channel.
- Produces: `CrossCheckInspector(primary, second, limit_of)`; `last_meta` extended with `second: {"provider", "model", "verdict": "fine|not_fine|error"}` and `flags`; fraud signals `second_opinion_disagrees` and `second_opinion_unavailable`; settings `INSPECTOR_SECOND_OPINION: bool = False`, `INSPECTOR_SECOND_MODEL: str = ""`.

## Spec problems found

1. The spec wants a different "family"; the only other vision family wired in is Groq's preview Qwen (3-image cap, strict schema, preview status). A different Gemini tier is a different model but the same family; both count as a weaker or stronger cross-check, state which one is used in the README.
2. `auto_approve_limit` is per mandate (default 150, `min(AUTO_APPROVE_LIMIT, max_amount)` in `Shopper._t_propose_mandate`), and any order above it already needed a human purchase approval (rule P9). The second opinion therefore protects the **capture** of a high-value order a human already approved; say so, and demo it with A-102 (249 GEL).
3. Inspector does not know the mandate: pass `limit_of` as a callable bound after the service exists (`build_service` creates the inspector before `Daraji`).
4. `AI-08` (live vision rehearsal) is listed as a dependency but is only needed to choose the second model; the code is testable with fakes now.

---

### Task 1: CrossCheckInspector (TDD)

**Files:** Modify `backend/src/daraji_backend/agent/inspector.py`. Test `backend/tests/test_inspector_second_opinion.py`.

- [ ] **Step 1: Failing test** (fakes from `tests/test_inspector_agreement.py`: `QueueLLM`, `OK`, `MINOR`, `MAJOR`, `_order`):

```python
import pytest
from daraji_backend.agent.inspector import CrossCheckInspector, LLMInspector
from daraji_backend.agent.llm import LLMError
from tests.test_inspector_agreement import MAJOR, MINOR, OK, QueueLLM, _order

PHOTOS = [(b"jpg", "image/jpeg")]

def make(first, second, limit=150.0):
    return CrossCheckInspector(LLMInspector(QueueLLM(first), samples=3), LLMInspector(QueueLLM(second), samples=1), limit_of=lambda o: limit)

async def test_second_agrees_no_flag():
    insp = make([OK] * 3, [OK])
    order = _order(); order.total = 249
    v = await insp.inspect(order, PHOTOS)
    assert v.damage == "none" and insp.last_meta["flags"] == [] and insp.last_meta["second"]["verdict"] == "fine"

@pytest.mark.parametrize("second", [MINOR, MAJOR])
async def test_second_disagrees_flags(second):
    insp = make([OK] * 3, [second])
    order = _order(); order.total = 249
    await insp.inspect(order, PHOTOS)
    assert insp.last_meta["flags"] == ["second_opinion_disagrees"]

async def test_second_error_flags_unavailable():
    insp = make([OK] * 3, [LLMError("down", kind="unavailable")])
    order = _order(); order.total = 249
    await insp.inspect(order, PHOTOS)
    assert insp.last_meta["flags"] == ["second_opinion_unavailable"]

async def test_below_limit_never_calls_the_second_model():
    insp = make([OK] * 3, [])             # empty queue: a call would raise IndexError
    order = _order(); order.total = 129
    await insp.inspect(order, PHOTOS)
    assert insp.last_meta["flags"] == [] and "second" not in insp.last_meta

async def test_primary_defect_skips_the_second_model():
    insp = make([MAJOR] * 3, [])
    order = _order(); order.total = 249
    v = await insp.inspect(order, PHOTOS)
    assert v.damage == "major" and insp.last_meta["flags"] == []
```

- [ ] **Step 2:** `cd backend && uv run pytest tests/test_inspector_second_opinion.py -q` -> FAIL (`ImportError: CrossCheckInspector`).
- [ ] **Step 3: Implement**

```python
def is_fine(v: Verdict) -> bool:
    return v.product_match == "match" and v.damage == "none" and v.evidence_quality == "clear"

class CrossCheckInspector:
    """Second vision model must also say "fine" before a high-value order can be auto-captured."""

    def __init__(self, primary: LLMInspector, second: LLMInspector, limit_of):
        self.primary, self.second, self.limit_of = primary, second, limit_of
        self.last_meta: dict = {}

    async def inspect(self, order, photos):
        verdict = await self.primary.inspect(order, photos)
        meta = dict(self.primary.last_meta)
        meta["flags"] = list(meta.get("flags", []))
        if is_fine(verdict) and not meta.get("degraded") and order.total > self.limit_of(order):
            try:
                v2 = await self.second.inspect(order, photos)
            except (InvalidVerdict, LLMError, ValidationError, ValueError):
                meta["flags"].append("second_opinion_unavailable")
                meta["second"] = {"verdict": "error"}
            else:
                fine = is_fine(v2)
                m2 = self.second.last_meta
                meta["second"] = {"provider": m2.get("provider"), "model": m2.get("model"), "verdict": "fine" if fine else "not_fine"}
                if not fine:
                    meta["flags"].append("second_opinion_disagrees")
        self.last_meta = meta
        return verdict
```

- [ ] **Step 4:** PASS; commit `git -c commit.gpgsign=false commit -m "Inspector: cross-model second opinion for high-value captures"`.

### Task 2: Service routing and wiring (needs AI-60 channel)

**Files:** Modify `backend/src/daraji_backend/orchestrator/service.py` (only if AI-60 is not merged), `backend/src/daraji_backend/orchestrator/app.py`, `backend/src/daraji_backend/config.py`, `backend/.env.example`. Test `backend/tests/scenarios/test_second_opinion_flow.py`.

- [ ] **Step 1: Failing test** (harness; the order total 249 needs a human purchase approval first):

```python
async def high_value_held(h):
    order = await h.buy("A-102")                                  # 249 GEL > auto_approve_limit 150: NEEDS_APPROVAL
    assert order.state.value == "APPROVAL_PENDING"
    order = await h.service.human_approve(order.order_id)
    return await h.pay(order)

async def test_disagreement_sends_a_clean_looking_high_value_item_to_a_human(h):
    h.service.inspector = make([OK] * 3, [MINOR])
    h.service.inspector.limit_of = lambda o: h.service.db.get_mandate(o.mandate_id).terms.auto_approve_limit
    order = await high_value_held(h)
    await h.service.demo_deliver(order.order_id)
    res = await h.service.submit_photos(order.order_id, [(b"jpg", "image/jpeg")])
    assert res["order"].state.value == "HUMAN_REVIEW" and "second_opinion_disagrees" in res["order"].fraud_signals
    assert (await h.tbc_status(order.pay_id))["status"] == "WaitingConfirm"        # hold stays

async def test_agreement_captures(h):
    h.service.inspector = make([OK] * 3, [OK])
    h.service.inspector.limit_of = lambda o: h.service.db.get_mandate(o.mandate_id).terms.auto_approve_limit
    order = await high_value_held(h); await h.service.demo_deliver(order.order_id)
    assert (await h.service.submit_photos(order.order_id, [(b"jpg", "image/jpeg")]))["order"].state.value == "CAPTURED"
```

(import `make` and fakes from `tests/test_inspector_second_opinion.py`.)

- [ ] **Step 2:** Run -> FAIL until the flag merge in `Daraji._inspect` exists: `flags = (getattr(self.inspector, "last_meta", {}) or {}).get("flags", [])`; `order.fraud_signals = sorted(set(order.fraud_signals) | set(flags))` before `self.db.save_order(order)`.
- [ ] **Step 3:** Settings `INSPECTOR_SECOND_OPINION: bool = False`, `INSPECTOR_SECOND_MODEL: str = ""` (+ `.env.example` lines with a comment that the model id must be verified and the Groq vision model is preview). `build_service`: after `LLMInspector(...)` creation, when enabled and model set, `second_llm = make_llm(s.model_copy(update={"LLM_FALLBACK_PROVIDER": ""}), model=s.INSPECTOR_SECOND_MODEL)`; `inspector = CrossCheckInspector(inspector, LLMInspector(second_llm, lookup, samples=1), limit_of=lambda o: ...)`, where `limit_of` is set after `service = Daraji(...)` (assign `service.inspector.limit_of = lambda o: service.db.get_mandate(o.mandate_id).terms.auto_approve_limit`). Startup check: if enabled but model empty, raise a clear `RuntimeError` instead of silently running without it.
- [ ] **Step 4:** `uv run ruff check . && uv run pytest -q` -> PASS (T1-T12 use `MockInspector`, unaffected). Commit `git -c commit.gpgsign=false commit -m "Wire second-opinion inspector behind INSPECTOR_SECOND_OPINION"`.

### Task 3: Live rehearsal

- [ ] **Step 1:** Choose the second model: run a small script listing models and test one vision call on a photo from the AI-58 set; record id, family, tier in the plan notes. If Groq qwen is used, keep delivery photos + reference <= 3 images.
- [ ] **Step 2:** `INSPECTOR_SECOND_OPINION=true INSPECTOR_SECOND_MODEL=<verified id>` and run the A-102 flow with a good photo (expect CAPTURED, two `llm_calls` provider/model pairs if AI-49 is merged) and with a photo where the models are known to disagree (use one from the AI-58 `minor` class, expect HUMAN_REVIEW). Record both in the README AI section; state which family was the second opinion.

## Acceptance criteria

- [ ] Disagreement (or second-model error) on a fine-looking order above the mandate's `auto_approve_limit` ends in HUMAN_REVIEW with the hold intact (test above).
- [ ] Below the limit, on a defect, or with the feature off, the second model is never called (no cost, no behavior change).
- [ ] Scenarios T1-T12 and the AI-57/AI-13 tests unchanged and green.

## Risks

- Two models disagreeing often means many human reviews on high-value orders: acceptable (safe direction) but measure the disagreement rate on the AI-58 `ok` photos before the demo.
- The second model may be weaker (preview, different prompt behavior with the Georgian system prompt); judge it on the labeled set, not on faith.
- Extra latency (sequential): primary 3 samples then second 1 call; keep within the chat/UI wait budget or run the second concurrently only when the first sample set is already fine.

## Owner notes

P2 and last in the order. Lazare owns; `service.py` merge is shared with AI-60 (do AI-60 first). No Jaba review required since settlement is untouched, but tell Jaba a new fraud-signal name appears in the console.
