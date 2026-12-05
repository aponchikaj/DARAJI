# AI-10 Token budget for the backup (Groq free-tier TPM) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A full 12-step Shopper loop on the Groq backup never sends a request above the account's tokens-per-minute budget (about 8K on the free plan for gpt-oss): tool descriptions are slimmed for the backup and, when masking is not enough, whole old turns are dropped, without ever splitting a `tool_use` / `tool_result` pair.

**Architecture:** `Shopper._chat` (`agent/shopper.py`) sends `fit_budget(s.messages, state, system, TOOLS)` every step. `agent/context.py` already has `estimate_tokens(*parts)` (characters / `CHARS_PER_TOKEN_EST = 2.0`, pessimistic for Georgian), `MAX_INPUT_TOKENS_EST = 6000` and `fit_budget`, which picks the least masking level (keep 2, 1, 0 recent tool-result rounds) that fits, and gives up (returns the fully masked view) when even that does not fit. Gaps: the full five-part tool descriptions are always sent; there is no way to shrink below full masking; and the same 6000 budget is applied to Gemini although only Groq needs it. This plan adds `trim_turns` (drop whole oldest turns) as the last step of `fit_budget`, `slim_tools` plus a Groq-only second fit inside `GroqLLM.chat`, and moves both budgets into settings. Stored `s.messages` are never modified.

**Tech Stack:** Python 3.11, groq SDK, pytest (no DB needed).

**Spec:** TASKS.md AI-10 (GROQ-10); `docs/research/ai-agent/05-groq-fallback.md` section 4 (free plan: gpt-oss 30 RPM, 8K TPM; slim tool descriptions, cap history).

## Global Constraints

- Provider-specific code in `agent/llm.py` only (`slim_tools`, Groq fit); generic history logic in `agent/context.py`.
- The `<state>` block sits on the current user message, which is never dropped, so mandate, checkout ids and last decision survive any trimming.
- New settings go into `backend/.env.example` in the same commit; keys only in `.env.local`; Georgian strings Mkhedruli.
- `cd backend && uv run ruff check . && uv run pytest -q` before each commit.

## Files

- Modify: `backend/src/daraji_backend/agent/context.py` (`trim_turns`, `fit_budget`), `backend/src/daraji_backend/agent/llm.py` (`slim_tools`, `GroqLLM`, `_make_groq`), `backend/src/daraji_backend/agent/shopper.py` (pass the budget), `backend/src/daraji_backend/config.py`, `backend/.env.example`, `backend/scripts/check_llm.py`
- Test: `backend/tests/test_agent_context.py` (extend), `backend/tests/test_groq_budget.py` (new)

**Interfaces**
- Produces: `context.trim_turns(messages, budget) -> list[dict]`; `fit_budget(messages, state, system, tools, budget=MAX_INPUT_TOKENS_EST)` (same signature, new last resort); `llm.slim_tools(tools) -> list[dict]`; `GroqLLM(..., prompt_budget: int | None = None)`; settings `AGENT_CONTEXT_TOKEN_BUDGET` (default 24000, every provider) and `GROQ_PROMPT_TOKEN_BUDGET` (default 6000, Groq only).
- Consumes: message shapes of `s.messages` (plain-string user message starts a turn; assistant block lists; user tool-result lists).

---

### Task 1: `trim_turns` and the last-resort step in `fit_budget`

- [ ] **Step 1: Failing tests** appended to `backend/tests/test_agent_context.py` (already imports `json`, `NS`):

```python
from daraji_backend.agent.context import estimate_tokens, fit_budget, trim_turns


def _round(i, size=600):
    uid = f"tu_{i}"
    return [
        {"role": "assistant", "content": [NS(type="tool_use", id=uid, name="search_products", input={"query": "q"})]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": uid, "content": "x" * size}]},
    ]


def _history(turns, rounds=3):
    msgs = []
    for t in range(turns):
        msgs.append({"role": "user", "content": f"თხოვნა {t}"})
        for r in range(rounds):
            msgs += _round(t * 10 + r)
        msgs.append({"role": "assistant", "content": [NS(type="text", text=f"პასუხი {t}")]})
    return msgs


def _paired(msgs):
    uses = {b.id for m in msgs if m["role"] == "assistant" for b in m["content"] if b.type == "tool_use"}
    results = {b["tool_use_id"] for m in msgs if m["role"] == "user" and not isinstance(m["content"], str)
               for b in m["content"]}
    return uses == results


def _size(msgs):
    return estimate_tokens(json.dumps([m["content"] if isinstance(m["content"], str) else
                                       [getattr(b, "text", None) or getattr(b, "input", None) or b["content"] for b in m["content"]]
                                       for m in msgs], ensure_ascii=False))


def test_trim_turns_drops_oldest_whole_turns_and_keeps_pairs():
    msgs = _history(6)
    out = trim_turns(msgs, _size(msgs) // 2)
    assert len(out) < len(msgs) and _paired(out) and out[-1] == msgs[-1]
    assert out[0]["role"] == "user" and isinstance(out[0]["content"], str)


def test_trim_turns_keeps_the_current_turn_even_if_over_budget():
    msgs = _history(1, rounds=8)
    assert trim_turns(msgs, 10) == msgs


def test_fit_budget_falls_back_to_dropping_turns():
    msgs = _history(8)
    state = "<state>x</state>"
    view = fit_budget(msgs, state, "sys", [], budget=1500)
    assert len(view) < len(msgs) and _paired(view)
    assert state in view[-1 if isinstance(view[-1]["content"], str) else 0]["content"] or any(
        state in m["content"] for m in view if isinstance(m["content"], str))
```

- [ ] **Step 2: Run** `cd backend && uv run pytest -q tests/test_agent_context.py -k "trim or falls_back"`. Expected FAIL: `ImportError: cannot import name 'trim_turns'`.
- [ ] **Step 3: Implement** in `agent/context.py`:

```python
def _turn_starts(messages: list[dict]) -> list[int]:
    return [i for i, m in enumerate(messages) if m["role"] == "user" and isinstance(m["content"], str)]


def trim_turns(messages: list[dict], budget: int) -> list[dict]:
    """Drop whole oldest turns (a plain user message and everything up to the next one) until the history fits.

    A turn holds complete tool_use / tool_result pairs, so pairing survives. The last turn is never dropped.
    """
    out = list(messages)
    starts = _turn_starts(out)
    while len(starts) > 1 and estimate_tokens(_plain(out)) > budget:
        out = out[starts[1]:]
        starts = _turn_starts(out)
    return out
```

and at the end of `fit_budget` replace `return view` by:

```python
    return trim_turns(view, max(budget - fixed, 0))
```

(the `_plain` helper already exists in `context.py`). Because `view_for_llm` puts `<state>` on the last plain user message and that turn is kept, the state is always present.
- [ ] **Step 4: Run** the new tests and the whole file. Expected PASS (simplify the last assertion of the third test to `any(state in m["content"] for m in view if isinstance(m["content"], str))` if it reads awkwardly).
- [ ] **Step 5: Commit** `git -c commit.gpgsign=false commit -m "Context: drop whole old turns when masking is not enough (AI-10)"`

### Task 2: Slim tools and a Groq-only fit inside `GroqLLM.chat`

- [ ] **Step 1: Failing tests** `backend/tests/test_groq_budget.py` (helpers `groq_llm`, `resp`, `tool_call` come from `tests/test_llm_groq.py`; `_history` from Task 1 can be copied):

```python
"""AI-10: Groq backup request budget (no network)."""

from __future__ import annotations

import json

from daraji_backend.agent.context import estimate_tokens
from daraji_backend.agent.llm import slim_tools
from daraji_backend.agent.shopper import SYSTEM, TOOLS
from tests.test_llm_groq import groq_llm, resp, tool_call


def test_slim_tools_keep_names_and_required_but_shrink():
    slim = slim_tools(TOOLS)
    assert [t["name"] for t in slim] == [t["name"] for t in TOOLS]
    assert [t["input_schema"]["required"] for t in slim] == [t["input_schema"]["required"] for t in TOOLS]
    assert estimate_tokens(slim) < estimate_tokens(TOOLS) * 0.6
    assert all("Returns:" in t["description"] for t in slim)


async def test_groq_chat_sends_slim_tools_and_stays_under_budget_for_12_steps():
    budget = 5000
    steps = [resp(tool_calls=[tool_call(f"c{i}", "search_products", '{"query":"q"}')], finish="tool_calls")
             for i in range(11)]
    llm, comp = groq_llm(steps + [resp(content="მზადაა")], prompt_budget=budget)
    messages = [{"role": "user", "content": "<state>…</state>\n\nმინდა ყურსასმენი"}]
    for _ in range(12):
        out = await llm.chat(system=SYSTEM, messages=messages, tools=TOOLS)
        uses = [b for b in out.content if b.type == "tool_use"]
        messages.append({"role": "assistant", "content": out.content})
        if not uses:
            break
        messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": u.id, "content": json.dumps({"ok": True, "items": ["x" * 300] * 8})}
            for u in uses]})
    for call in comp.calls:
        sent = estimate_tokens(call["messages"], call["tools"])
        assert sent <= budget
        ids = [m["tool_call_id"] for m in call["messages"] if m["role"] == "tool"]
        called = [c["id"] for m in call["messages"] if m.get("tool_calls") for c in m["tool_calls"]]
        assert sorted(ids) == sorted(called)  # pairs intact in what Groq receives
    assert len(comp.calls[0]["tools"][0]["function"]["description"]) < len(TOOLS[0]["description"])
```

- [ ] **Step 2: Run.** Expected FAIL: `ImportError: cannot import name 'slim_tools'`.
- [ ] **Step 3: Implement** in `agent/llm.py` (module level, near the Groq constants):

```python
_RETURNS = re.compile(r"Returns:.*?(?=\s(?:Errors|Check|Explain|On DENY):|$)", re.S)


def slim_tools(tools: list[dict]) -> list[dict]:
    """Backup-only tool list (Groq TPM): first sentence + Returns clause, no per-parameter prose, schema intact."""
    out = []
    for t in tools:
        desc = t["description"]
        returns = _RETURNS.search(desc)
        props = {k: {kk: vv for kk, vv in v.items() if kk != "description"}
                 for k, v in t["input_schema"]["properties"].items()}
        out.append({
            "name": t["name"],
            "description": desc.split(". ")[0].rstrip(".") + "." + (" " + returns.group(0).strip() if returns else ""),
            "input_schema": {**t["input_schema"], "properties": props},
        })
    return out
```

(`import re` at the top.) In `GroqLLM.__init__` add `prompt_budget: int | None = None`; in `chat`:

```python
        if self.prompt_budget:
            tools = slim_tools(tools)
            from daraji_backend.agent.context import estimate_tokens, trim_turns  # llm.py stays import-light

            messages = trim_turns(messages, max(self.prompt_budget - estimate_tokens(system, tools), 500))
```

before building `kw`. `_make_groq` passes `prompt_budget=s.GROQ_PROMPT_TOKEN_BUDGET`. Direct `GroqLLM(...)` without the argument keeps old behavior (existing tests unchanged).
- [ ] **Step 4: Run** `uv run pytest -q tests/test_groq_budget.py tests/test_llm_groq.py tests/test_agent_context.py`. Expected PASS. If the 0.6 ratio fails, print both sizes and adjust `_RETURNS`, not the threshold.
- [ ] **Step 5: Commit** `git -c commit.gpgsign=false commit -m "LLM: slim tools and turn trimming for the Groq backup (AI-10)"`

### Task 3: Settings, and Gemini stops sharing the Groq budget

- [ ] **Step 1: Failing test** appended to `tests/test_agent_context.py`:

```python
def test_default_context_budget_is_larger_than_the_groq_budget():
    from daraji_backend.config import Settings
    s = Settings(_env_file=None)
    assert s.AGENT_CONTEXT_TOKEN_BUDGET > s.GROQ_PROMPT_TOKEN_BUDGET >= 1000
```

- [ ] **Step 2: Run.** Expected FAIL: `AttributeError` on the missing settings.
- [ ] **Step 3: Implement.** `config.py`: `AGENT_CONTEXT_TOKEN_BUDGET: int = Field(24000, gt=1000)` and `GROQ_PROMPT_TOKEN_BUDGET: int = Field(6000, gt=1000)`; both documented in `.env.example`. In `Shopper._chat` pass `budget=self.service.s.AGENT_CONTEXT_TOKEN_BUDGET` to `fit_budget`. This keeps Gemini calls (1M context) from losing history to a Groq-sized cap; Groq gets its own, tighter fit in `GroqLLM.chat`.
- [ ] **Step 4: Run** the full suite. Expected PASS. Commit `git -c commit.gpgsign=false commit -m "Config: separate context budgets for primary and Groq backup (AI-10)"`.

### Task 4: Calibrate against real usage

- [ ] **Step 1:** `GroqLLM` records provider usage through `usage.meter` (AI-49 `llm_calls`, column `tokens_in`). After one real run with `LLM_FORCE_FALLBACK=true`, read the largest per-call `tokens_in` and compare it with our estimate for the same request: `SELECT max(tokens_in), avg(tokens_in) FROM llm_calls WHERE provider='groq' AND kind='chat'`.
- [ ] **Step 2:** If real/estimate differs by more than 25 percent, change `CHARS_PER_TOKEN_EST` in `context.py`. Open https://console.groq.com/docs/rate-limits and https://console.groq.com/settings/limits to confirm the account's TPM and whether `max_completion_tokens` (`GROQ_MAX_CHAT_TOKENS = 4096`) counts toward it; if it does, lower that cap or `GROQ_PROMPT_TOKEN_BUDGET` so prompt plus completion stays under TPM.
- [ ] **Step 3:** Run a real 12-step scenario on the backup and check no 413/429 in the `llm_calls.error_kind` column (or logs). Commit `git -c commit.gpgsign=false commit -m "Calibrate Groq token estimate"` only if a constant changed.

## Acceptance (TASKS.md)

- A 12-step loop on the backup stays under the account TPM (Task 2 simulation, Task 4 live check) or is truncated without breaking pairing (pairing assertions in both test files).

## Risks and open questions

- Spec problem: the working tree already applies `fit_budget` with a fixed 6000 budget to every provider (Gemini included) and shopper.py calls it; Task 3 makes that budget configurable and gives Groq its own. If the other agent's work is merged first, build on it rather than re-creating `estimate_tokens`.
- Georgian tokenization on gpt-oss is unmeasured; 2 characters per token is a pessimistic default that Task 4 corrects with `llm_calls` data.
- Dropped turns lose old product details for the backup only; the `<state>` block carries mandate, open checkouts and last decision. AI-22 (summaries) will cover long chats.
- On the Developer plan set `GROQ_PROMPT_TOKEN_BUDGET` higher; nothing else changes.
- Owner: Nika's `backend/`; no contract, settlement or schema change.
