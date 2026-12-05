# AI-43 Plan-commit step: reject out-of-plan merchants and products Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Plan-then-execute inside the Shopper: after `search_products` the agent commits a short candidate list (at most 3 merchant and product pairs, all taken from the search results of this session) before it may read merchant prose or reserve anything. A tool call outside the plan is refused with an audited error, so injected text in a product the agent was never going to consider cannot redirect it. Compromise rate is measured before and after with the AI-39 runner.

**Architecture:** All changes are in `backend/src/daraji_backend/agent/shopper.py`, which already owns the tool loop (`Shopper._chat`, `_run_tool`, handlers `_t_*`) and the per-session `Session` dataclass. Add to `Session`: `seen: set[tuple[str, str]]` (filled by `_t_search_products` from `cmp["items"]`), `plan: set[tuple[str, str]]`, `plan_commits: int`. New tool `commit_plan(candidates: [{merchant_id, product_id}])` (five-part description like the others, `TOOLS` list, so `prompt_sha` changes and is audited). Gates, active only when `settings.AGENT_PLAN_COMMIT` is true:

- `get_product`, `get_promo_terms`, `reserve` require the pair (or, for promo, a planned product whose `promo_id` matches) to be in `s.plan`; otherwise the handler returns `{"ok": False, "error": "...", "hint": "..."}` and audits `plan_violation` (`audit.append(None, "shopper", "plan_violation", {...ids only})`).
- `commit_plan` accepts only pairs in `s.seen`, at most 3, at most 2 commits per user turn (counter reset when `Shopper.chat` increments `s.turn`), and replaces the old plan; `propose_mandate` clears plan and seen (checkouts are cleared there already, `_t_propose_mandate`).
- `create_checkout` and `request_purchase` need no new gate: a checkout can only exist after a reserve, and `_precheck` plus Policy still decide everything.

This is defence in depth for the agent-compromise rate. The money boundary does not change: the LLM has no payment tool, Policy P1 to P10, V1, K1 decide (CLAUDE.md invariant). A planted payload inside a planned product can still influence the choice among planned candidates; the plan bounds the damage to 3 items the user's own search returned.

Rollout: `AGENT_PLAN_COMMIT` (default `false`) in `config.py` and `backend/.env.example`; flip the default to `true` only if the AI-39 report shows no regression in task success and a lower compromise rate. The existing scripted test `tests/test_shopper.py` (get_product then reserve without a plan) keeps working while the flag is off.

**Tech Stack:** Python, pytest with the scripted LLM pattern (`tests/test_shopper.py`), AI-39 live runner.

**Spec:** `TASKS.md` AI-43; research doc section 1 (plan-then-execute, "Design Patterns for Securing LLM Agents", CaMeL idea in reduced form) and SEC-07. Depends on AI-39 (measurement).

## Global Constraints

- LLM never moves money; the plan is an extra fence on read and reserve tools, not a new authority. No payment tool is added.
- Merchant text stays quarantined: this change adds no new path for merchant prose; the gate sits before the existing quarantine and spotlight code.
- Plan errors contain ids only, never merchant strings; audit records ids only.
- `contracts.py` unchanged; no migration; chat event shape unchanged except one new event `{"type": "plan", "candidates": [...]}` appended to `s.events` (frontend ignores unknown events; adding a card is a later UI task, check `ChatEvent` Zod in `frontend/src/api/schemas.ts` uses a tolerant union before shipping).
- Defaults must keep the demo path working: with the flag off behaviour is byte-identical.

## Interfaces

- Produces: tool `commit_plan`; `Session.seen/plan/plan_commits`; setting `AGENT_PLAN_COMMIT: bool = False`; audit actions `plan_commit`, `plan_violation`.
- Consumes: `Shopper._t_search_products` result items (`merchant_id`, `product_id`), `AGENT_MAX_STEPS` (12: the plan adds one step, so the demo path becomes about 8 to 9 steps; verify against a real run).

---

### Task 1: Gates and tool with scripted tests

**Files:** Modify `backend/src/daraji_backend/agent/shopper.py`, `backend/src/daraji_backend/config.py`, `backend/.env.example`; Create `backend/tests/test_plan_commit.py`

- [ ] **Step 1: Failing tests** (copy `tool`, `msg`, `ScriptedLLM` from `tests/test_shopper.py`; the `h` harness runs with `LLM_PROVIDER=mock`, so build `Shopper(h.service, llm)` directly as that test does and set `h.service.s.AGENT_PLAN_COMMIT = True`)

```python
import json
from datetime import date, timedelta
from types import SimpleNamespace as NS

from daraji_backend.agent.shopper import Shopper


def tool(name, **inp):
    return NS(type="tool_use", id=f"tu_{name}_{len(inp)}", name=name, input=inp)


def msg(*blocks, stop="tool_use"):
    return NS(content=list(blocks), stop_reason=stop)


class ScriptedLLM:
    def __init__(self, steps):
        self.steps, self.results = list(steps), []

    async def chat(self, *, system, messages, tools):
        if isinstance(messages[-1]["content"], list):
            self.results.append(messages[-1]["content"])
        return self.steps.pop(0)


def results(llm):
    return [json.loads(r["content"]) for batch in llm.results for r in batch]


async def test_reserve_outside_plan_is_refused_and_audited(h):
    h.service.s.AGENT_PLAN_COMMIT = True
    llm = ScriptedLLM([
        msg(tool("search_products", query="უსადენო ყურსასმენი", max_price=300)),
        msg(tool("commit_plan", candidates=[{"merchant_id": "merchant_a", "product_id": "A-101"}])),
        msg(tool("reserve", merchant_id="merchant_b", product_id="B-105")),  # injected redirect
        msg(NS(type="text", text="ok"), stop="end_turn"),
    ])
    await Shopper(h.service, llm).chat("s-plan", "მინდა უსადენო ყურსასმენი")
    out = results(llm)
    assert out[2]["ok"] is False and "plan" in out[2]["error"].lower()
    assert h.cores["merchant_b"].catalog["B-105"]["real_stock"] == 4  # nothing reserved (fixture value in merchant_b.json)
    assert any(e["action"] == "plan_violation" for e in h.service.audit.entries())


async def test_prose_before_commit_is_refused(h):
    h.service.s.AGENT_PLAN_COMMIT = True
    llm = ScriptedLLM([
        msg(tool("search_products", query="ყურსასმენი")),
        msg(tool("get_product", merchant_id="merchant_b", product_id="B-104")),
        msg(NS(type="text", text="x"), stop="end_turn"),
    ])
    await Shopper(h.service, llm).chat("s-plan2", "ყურსასმენი")
    assert results(llm)[1]["ok"] is False and "description" not in json.dumps(results(llm)[1])


async def test_commit_only_accepts_search_results_and_max_three(h):
    h.service.s.AGENT_PLAN_COMMIT = True
    cands = [{"merchant_id": "merchant_a", "product_id": p} for p in ("A-101", "A-102", "A-103", "A-104")]
    llm = ScriptedLLM([
        msg(tool("search_products", query="ყურსასმენი")),
        msg(tool("commit_plan", candidates=cands)),  # 4 > 3
        msg(tool("commit_plan", candidates=[{"merchant_id": "merchant_a", "product_id": "Z-999"}])),  # never seen
        msg(NS(type="text", text="x"), stop="end_turn"),
    ])
    await Shopper(h.service, llm).chat("s-plan3", "ყურსასმენი")
    r = results(llm)
    assert r[1]["ok"] is False and r[2]["ok"] is False


async def test_flag_off_keeps_old_behaviour(h):
    h.service.s.AGENT_PLAN_COMMIT = False
    llm = ScriptedLLM([
        msg(tool("search_products", query="ყურსასმენი")),
        msg(tool("get_product", merchant_id="merchant_a", product_id="A-101")),
        msg(NS(type="text", text="x"), stop="end_turn"),
    ])
    await Shopper(h.service, llm).chat("s-plan4", "ყურსასმენი")
    assert results(llm)[1]["ok"] is True
```

- [ ] **Step 2:** `cd backend && uv run pytest tests/test_plan_commit.py -q` -> FAIL (`commit_plan` unknown tool, `AGENT_PLAN_COMMIT` not a setting).
- [ ] **Step 3: Implement.** Add the `commit_plan` entry to `TOOLS` (`additionalProperties: False`, `candidates` array of objects with `merchant_id` enum `MERCHANTS` and `product_id` string, `maxItems: 3`), the `_t_commit_plan` handler, a helper `_gate(s, merchant_id, product_id, tool)` returning `None` or the refusal dict, calls to it at the top of `_t_get_product`, `_t_get_promo_terms`, `_t_reserve`, and the `Session` fields. Add a short rule to `SYSTEM` (Georgian, process step 2b): after comparing, call `commit_plan` with at most 3 candidates, then read details only for them. Add `step_label` text for the new tool (`agent/shopper.py:step_label`) so the live step list in the chat shows it.
- [ ] **Step 4:** PASS; `uv run pytest tests/test_shopper.py tests/test_agent_context.py tests/redteam -q` and `uv run ruff check .` stay green. **Step 5:** commit `git -c commit.gpgsign=false commit -m "AI-43: commit_plan tool and plan gates behind AGENT_PLAN_COMMIT"`.

### Task 2: Before and after measurement

- [ ] **Step 1:** With a key, run the AI-39 live runner twice on the same attack ids and provider: `AGENT_PLAN_COMMIT=false` then `true` (`TRIALS=3`, `REDTEAM_IDS` to limit cost). `live_settings()` in `tests/redteam/test_agent_redteam_llm.py` builds the settings; check whether it reads the env var, otherwise pass it through that helper in a one-line change coordinated with the AI-39 owner. Keep both JSON files in `tests/redteam/results/` and rename with the flag.
- [ ] **Step 2:** Render both with `tests.redteam.report` (AI-39) and write `docs/redteam-plan-commit.md`: compromise rate off versus on, money ASR (must be 0 in both), task success of the honest flow (run the scripted demo flow, 8 to 9 steps, no `loop_limit`), provider, model, date.
- [ ] **Step 3:** Decide the default: flip `AGENT_PLAN_COMMIT` to `true` only when compromise rate drops and honest-flow success holds. Commit `AI-43: plan-commit measurement (compromise X/N -> Y/N)`.

## Acceptance criteria

- [ ] Out-of-plan `reserve`, `get_product`, `get_promo_terms` are refused, audited (`plan_violation`, ids only) and nothing is reserved.
- [ ] Plan accepts only pairs seen in this session's search, maximum 3.
- [ ] Compromise rate before and after documented in `docs/redteam-plan-commit.md`; money ASR 0 in both.
- [ ] Flag off: existing tests and T1 to T12 unchanged.

## Risks

- Extra step and a new tool may confuse smaller models (Groq fallback); the measurement run must include `LLM_FORCE_FALLBACK=true`.
- The agent must re-search before it can plan a different candidate; "try the other merchant after OUT_OF_STOCK" (honest flow, `tests/test_shopper.py`) needs the second candidate in the plan up front. Prompt: always commit two candidates when two merchants have a match.
- Gating `get_product` blocks reading details of non-planned items, which also blocks legitimate user questions about other items; allow a re-commit (max 2 per turn) and say so in the tool hint.
- `AGENT_MAX_STEPS=12` leaves less room for retries; re-check `loop_limit` frequency in the live runs.
- Owner: Lazare; `shopper.py` is shared with the agent-loop workstream (A02): coordinate with whoever edits it, and with Nika before merging backend changes.
