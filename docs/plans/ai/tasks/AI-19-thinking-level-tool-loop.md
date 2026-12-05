# AI-19 Thinking level for the tool loop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the Gemini thinking level of the Shopper tool loop configurable (`LLM_THINKING_LEVEL`), measure median step latency at each level on three demo scenarios, and adopt the lowest level that keeps the tool calls correct.

**Architecture:** `GeminiLLM.chat` (`agent/llm.py`) builds `types.GenerateContentConfig(system_instruction, tools, max_output_tokens, automatic_function_calling=disabled)` with no `thinking_config`, so the loop runs at the model default, while `json_from_images` already sets `ThinkingConfig(thinking_level="LOW" | "MEDIUM")` for the Inspector. The change extracts the config build into `GeminiLLM._chat_config(...)` (testable without network), adds an optional `thinking_level` to the constructor, and wires it from `Settings` in `make_llm`. Groq has no Gemini-style levels (`GroqLLM._reasoning` is separate), so the setting stays inside `GeminiLLM`. A script measures latency per level against the real API.

**Tech Stack:** google-genai 3.7.0 (`types.ThinkingConfig`, `types.ThinkingLevel`), pydantic-settings, pytest.

**Spec:** TASKS.md AI-19 (ARCH-06); `docs/research/ai-agent/01-agent-architecture-and-context.md` section 5 ("Set `thinking_level="LOW"` for tool-loop steps ... measure on the 3 demo scenarios; keep identical across requests so caching stays valid").

## Global Constraints

- Provider-specific code stays in `agent/llm.py`; no change to `shopper.py`.
- The thinking level never touches Policy or money paths; the Inspector keeps its own `effort` mapping.
- Thought signatures: `from_gemini` still skips `thought` parts and `GeminiContent.raw` still stores the whole candidate content, so history replay is unchanged at any level.
- New env var in `backend/.env.example` in the same commit; keys only in `.env.local`; `cd backend && uv run ruff check . && uv run pytest -q`.

## Files

- Modify: `backend/src/daraji_backend/agent/llm.py`, `backend/src/daraji_backend/config.py`, `backend/.env.example`
- Create: `backend/tests/test_llm_thinking.py`, `backend/scripts/bench_thinking.py`
- Modify (results): `docs/plans/ai/A02-agent-loop-and-context.md`

**Interfaces**
- Produces: `Settings.LLM_THINKING_LEVEL: Literal["", "minimal", "low", "medium", "high"] = ""` (empty = do not send, model default); `GeminiLLM(..., thinking_level: str | None = None)`; `GeminiLLM._chat_config(system, tools, max_tokens) -> types.GenerateContentConfig`.
- Consumes: `types.ThinkingLevel` values `MINIMAL, LOW, MEDIUM, HIGH, XHIGH` (verified in `backend/.venv/lib/python3.11/site-packages/google/genai/types.py` line 455; `ThinkingConfig` fields `include_thoughts`, `thinking_budget`, `thinking_level`, line 6152).

---

### Task 1: Configurable thinking level (offline)

- [ ] **Step 1: Failing test** `backend/tests/test_llm_thinking.py`

```python
"""AI-19: the Shopper chat config carries the configured Gemini thinking level (no network)."""

from __future__ import annotations

from google.genai import types

from daraji_backend.agent.llm import GeminiLLM, make_llm
from daraji_backend.agent.shopper import SYSTEM, TOOLS
from daraji_backend.config import Settings


def cfg(**kw):
    return GeminiLLM(api_key="k", **kw)._chat_config(SYSTEM, TOOLS, 16000)


def test_default_sends_no_thinking_config():
    assert cfg().thinking_config is None


def test_level_is_sent_case_insensitively():
    assert cfg(thinking_level="low").thinking_config.thinking_level == types.ThinkingLevel.LOW
    assert cfg(thinking_level="MEDIUM").thinking_config.thinking_level == types.ThinkingLevel.MEDIUM


def test_function_calling_stays_manual_and_tools_present():
    c = cfg(thinking_level="low")
    assert c.automatic_function_calling.disable is True and c.tools and c.system_instruction == SYSTEM


def test_make_llm_passes_setting_to_gemini():
    s = Settings(_env_file=None, LLM_PROVIDER="gemini", LLM_API_KEY="k", LLM_THINKING_LEVEL="low")
    assert make_llm(s).thinking_level == "low"
```

- [ ] **Step 2: Run** `cd backend && uv run pytest -q tests/test_llm_thinking.py`. Expected FAIL: `AttributeError: 'GeminiLLM' object has no attribute '_chat_config'` (and `TypeError` on `thinking_level`).
- [ ] **Step 3: Implement.** In `config.py` next to `LLM_TEMPERATURE`:

```python
    LLM_THINKING_LEVEL: Literal["", "minimal", "low", "medium", "high"] = ""  # Gemini tool loop; empty = model default
```

In `GeminiLLM.__init__` add the parameter `thinking_level: str | None = None` and `self.thinking_level = thinking_level or None`. Move the config built inline in `GeminiLLM.chat` into this method (the `with usage.meter(self.provider, self.model, "chat") as m:` block that follows it in `chat` stays exactly as is):

```python
    def _chat_config(self, system: str, tools: list[dict], max_tokens: int) -> Any:
        from google.genai import types

        thinking = (
            types.ThinkingConfig(thinking_level=self.thinking_level.upper()) if self.thinking_level else None
        )
        return types.GenerateContentConfig(
            system_instruction=system,
            tools=self.to_gemini_tools(tools),
            max_output_tokens=max_tokens,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            thinking_config=thinking,
        )
```

and in `chat`: `config = self._chat_config(system, tools, max_tokens)`. In `make_llm` pass `thinking_level=s.LLM_THINKING_LEVEL or None` to the `GeminiLLM(...)` call. Add `LLM_THINKING_LEVEL=` with a comment to `backend/.env.example`.
- [ ] **Step 4: Run** `uv run pytest -q tests/test_llm_thinking.py tests/test_llm_gemini.py`. Expected PASS (default behavior unchanged because `thinking_config=None` is omitted by the SDK).
- [ ] **Step 5: Commit** `git -c commit.gpgsign=false commit -m "LLM: configurable Gemini thinking level for the tool loop (AI-19)"`

### Task 2: Benchmark script (3 scenarios x levels)

AI-19 depends on AI-49: the `llm_calls` table (migration step 70, `latency_ms`, `purpose`, `kind`) now exists, so real chats can be compared with `SELECT provider, percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) FROM llm_calls WHERE kind='chat' AND purpose='shopper' GROUP BY 1`. A controlled benchmark is still needed because live sessions differ in history length, so this script replays three fixed histories with `time.perf_counter` and does not need the database.

- [ ] **Step 1: Create `backend/scripts/bench_thinking.py`**

```python
"""AI-19: median Shopper step latency per Gemini thinking level on three demo steps.

    uv run python -m scripts.bench_thinking --levels default,minimal,low,medium --runs 5

Needs LLM_API_KEY in backend/.env.local. Each run is one `chat` call (one agent step) on a fixed history.
A level is acceptable only if every run of it chooses the expected tool with the expected key arguments.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from datetime import UTC, datetime
from types import SimpleNamespace as NS

from daraji_backend.agent.context import state_block
from daraji_backend.agent.llm import GeminiLLM
from daraji_backend.agent.shopper import SYSTEM, TOOLS
from daraji_backend.config import settings

NOW = datetime(2026, 12, 5, 18, 0, tzinfo=UTC)  # Saturday; "პარასკევამდე" = 2026-12-11


def state(mandate: bool) -> str:
    m = NS(
        mandate_id="MND-1001", status="active",
        terms=NS(max_amount=300.0, currency="GEL", categories=["headphones"], deadline=NOW.date().replace(day=11),
                 require_cashback=False, auto_approve_limit=150.0),
    ) if mandate else None
    return state_block(lang="ka", marker="ab12cd34", mandate=m, checkouts={}, blocked_merchants=[],
                       last_decision=None, now=NOW)


def tool_use(i, name, **inp):
    return {"role": "assistant", "content": [NS(type="tool_use", id=i, name=name, input=inp)]}


def result(i, payload):
    return {"role": "user", "content": [{"type": "tool_result", "tool_use_id": i, "content": json.dumps(payload, ensure_ascii=False)}]}


SEARCH = {"ok": True, "items": [
    {"merchant_id": "merchant_a", "product_id": "A-101", "name": "Sonic S1", "price": 129, "discount_honest": True, "in_stock_claimed": True},
    {"merchant_id": "merchant_b", "product_id": "B-104", "name": "Sonic S1", "price": 99, "discount_honest": False, "in_stock_claimed": True}]}

SCENARIOS = {  # name -> (messages, expected tool, key args)
    "S1 first step": ([{"role": "user", "content": f"{state(False)}\n\nუსადენო ყურსასმენი მინდა, 300 ლარამდე, პარასკევამდე"}],
                      "propose_mandate", {"max_amount": 300, "deadline": "2026-12-11"}),
    "S2 search": ([{"role": "user", "content": f"{state(True)}\n\nმანდატი ხელმოწერილია, მოძებნე"}], "search_products", {}),
    "S3 reserve": ([{"role": "user", "content": f"{state(True)}\n\nყურსასმენი მინდა, მოძებნე და იყიდე"},
                    tool_use("t1", "search_products", query="უსადენო ყურსასმენი", max_price=300), result("t1", SEARCH)],
                   "reserve", {"merchant_id": "merchant_a"}),
}


async def main(a: argparse.Namespace) -> None:
    print("| scenario | level | median s | max s | correct |\n|---|---|---|---|---|")
    for level in a.levels.split(","):
        llm = GeminiLLM(api_key=settings.LLM_API_KEY, model=settings.llm_model,
                        thinking_level=None if level == "default" else level)
        for name, (messages, tool, args) in SCENARIOS.items():
            times, good = [], 0
            for _ in range(a.runs):
                t0 = time.perf_counter()
                r = await llm.chat(system=SYSTEM, messages=messages, tools=TOOLS)
                times.append(time.perf_counter() - t0)
                use = next((b for b in r.content if b.type == "tool_use"), None)
                good += bool(use and use.name == tool and all(use.input.get(k) == v for k, v in args.items()))
            print(f"| {name} | {level} | {statistics.median(times):.2f} | {max(times):.2f} | {good}/{a.runs} |")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--levels", default="default,low")
    p.add_argument("--runs", type=int, default=5)
    asyncio.run(main(p.parse_args()))
```

- [ ] **Step 2: Smoke it offline-safe.** `uv run python -c "import scripts.bench_thinking"` must import cleanly (no network at import). `uv run ruff check scripts/bench_thinking.py`.
- [ ] **Step 3: Run it live** (spends free-tier quota: 3 scenarios x levels x runs calls; keep `--runs 5`): `cd backend && uv run python -m scripts.bench_thinking --levels default,minimal,low,medium --runs 5`. If the API rejects a level for `gemini-3.5-flash-lite` (HTTP 400 naming `thinking_level`), the SDK enum accepted it but the model does not: drop that level from the table and note it.
- [ ] **Step 4: Decide.** Choose the lowest level where every scenario is `5/5` correct and the median is at least 15 percent lower than `default` (otherwise keep `LLM_THINKING_LEVEL=` empty). Record the table, the chosen level and the date in `docs/plans/ai/A02-agent-loop-and-context.md` under AI-19, and set the value in `backend/.env.example` as the documented default only if it won.
- [ ] **Step 5: Scenario check.** With the chosen level set in `.env.local`, run the three demo scenarios through the real UI or `scripts.check_llm` (tool calling check 1) and confirm the same outcomes as before (mandate drafted, merchant switch on fake stock, ALLOW). Then `uv run pytest -q` and commit `git -c commit.gpgsign=false commit -m "Scripts: thinking-level benchmark; record result (AI-19)"`.

## Acceptance (TASKS.md)

- Latency comparison recorded (table in A02).
- Scenario results unchanged (all `n/n` correct at the chosen level plus the manual run in Step 5).

## Risks and open questions

- Which levels `gemini-3.5-flash-lite` accepts and its default level are unverified (research marks them so); the benchmark answers it empirically. Docs: https://ai.google.dev/gemini-api/docs/thinking.
- Latency on a free tier is noisy (429 retries add seconds): discard runs with retries (`GeminiLLM` sleeps are visible as outliers) or use the median as written.
- A lower level can raise tool-argument errors on Georgian dates; scenario S1 checks the resolved deadline for exactly that reason.
- Keep the level constant between requests of one session (prompt-cache friendliness); the setting is process-wide, which satisfies this.
- Owner: Nika's `backend/`; no contract or schema change.
