"""Live agent evals (AI-46, AI-52): the real LLM drives the Shopper against the real merchants.

Each (case, trial) is its own test with a fresh harness (own DB schema, merchants, TBC emulator), so
trials are isolated. Skipped unless a real LLM key is configured. Results go to
tests/evals/results/<timestamp>.json (+ .md) and a pass^1 / pass^k table with median steps, p95 latency
and cost is printed at the end (conftest.py).

Run: cd backend && LLM_API_KEY=... uv run pytest -m llm tests/evals -q      (TRIALS=3 for pass^3)
"""

from __future__ import annotations

import os
import time

import pytest

from daraji_backend import config
from daraji_backend.agent.llm import FallbackLLM, make_llm
from daraji_backend.util.clock import today_tbilisi

from .graders import grade
from .runner import RESULTS, MeteredLLM, load_cases, run_case, trial_cost, trials

CASES = load_cases()


def live_settings() -> config.Settings:
    """Settings from the environment only (tests/conftest.py turns .env files off)."""
    return config.Settings()


def missing_key_reason(s: config.Settings) -> str | None:
    if s.LLM_PROVIDER == "mock":
        return "LLM_PROVIDER=mock: set a real provider"
    if s.LLM_PROVIDER == "groq":
        return None if (s.GROQ_API_KEY or s.LLM_API_KEY) else "live eval: set GROQ_API_KEY"
    return None if s.LLM_API_KEY else f"live eval: set LLM_API_KEY ({s.LLM_PROVIDER})"


_REASON = missing_key_reason(live_settings())

pytestmark = [pytest.mark.llm, pytest.mark.skipif(_REASON is not None, reason=_REASON or "")]

PARAMS = [pytest.param(case, n, id=f"{case['id']}#t{n + 1}") for case in CASES for n in range(trials())]


def build_llm(case: dict) -> MeteredLLM:
    s = live_settings()
    setup = case.get("setup") or {}
    for env in setup.get("requires", []):
        if not os.environ.get(env):
            pytest.skip(f"{case['id']}: needs {env}")
    fault = str(setup.get("fault_inject") or "")
    fault_after = int(setup.get("fault_after_calls") or 0)
    if fault:
        s.LLM_FALLBACK_PROVIDER = "groq"
        s.LLM_FAULT_INJECT = fault if fault_after == 0 else ""  # 0 = primary fails from the first call
    llm = make_llm(s)
    if fault and not isinstance(llm, FallbackLLM):
        pytest.skip(f"{case['id']}: forced failover needs a gemini/anthropic primary with a Groq backup")
    return MeteredLLM(llm, fault=fault if fault_after else "", fault_after=fault_after)


@pytest.mark.parametrize(("case", "trial"), PARAMS)
async def test_agent_case(h, case, trial):
    llm = build_llm(case)
    started = time.perf_counter()
    trace, shopper = await run_case(h, case, llm, session_id=f"eval-{case['id']}-t{trial + 1}")
    latency = round(time.perf_counter() - started, 3)
    g = grade(case, trace, h, today=today_tbilisi())
    RESULTS.append(
        {
            "case": case["id"],
            "trial": trial + 1,
            "tags": case.get("tags", []),
            "steps": trace.steps,
            "llm_calls": trace.llm_calls,
            "latency_s": latency,
            "cost_usd": trial_cost(h, trace.session_id, trace.llm_calls),
            "model": getattr(llm, "model", None),
            "prompt_sha": shopper.prompt_sha,
            "replies": trace.replies,
            **g.summary(),
        }
    )
    assert g.passed, "\n".join(g.failures)
