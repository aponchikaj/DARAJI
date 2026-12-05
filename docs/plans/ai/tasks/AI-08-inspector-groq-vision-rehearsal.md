# AI-08 Inspector rehearsal on Groq vision (preview model) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Know before the demo whether `GroqLLM.json_from_images` can return a valid `Verdict` on a real photo with `VERDICT_SCHEMA` in strict mode, and, if it cannot, switch the vision fallback off so the Inspector fails closed to `HUMAN_REVIEW`.

**Architecture:** `LLMInspector._one` (`agent/inspector.py`) calls `llm.json_from_images(system, prompt, images, schema=VERDICT_SCHEMA)`; under `FallbackLLM` (`agent/llm.py`) that call goes Gemini first, then `GroqLLM.json_from_images`, which picks `vision_model` (default `qwen/qwen3.8-27b`, a preview model), keeps the first `GROQ_MAX_IMAGES = 3` images and sends `response_format={"type":"json_schema", ..., "strict": True}`. `VERDICT_SCHEMA` already has every property in `required` and `additionalProperties: false`, so the likely failure is the model or the image path, not the schema shape. The work is an offline guard test, a live rehearsal script, and (only if the rehearsal fails) a `LLM_VISION_FALLBACK` switch in `FallbackLLM`.

**Tech Stack:** Python 3.11, groq SDK 1.7, pytest-asyncio, existing `scripts/check_llm.py` style.

**Spec:** TASKS.md AI-08 (GROQ-09); `docs/research/ai-agent/05-groq-fallback.md` section 2 (models table, "Vision" and "Structured outputs" notes).

## Global Constraints

- Provider-specific code stays in `backend/src/daraji_backend/agent/llm.py`; the Inspector only calls the `json_from_images` interface.
- The Inspector describes, it never decides money; a failed or invalid verdict ends in `HUMAN_REVIEW` (`service._inspect` retries once, then `None`).
- `GROQ_API_KEY` lives only in `backend/.env.local`; the rehearsal script never prints it.
- New env vars go into `backend/.env.example` in the same commit. Backend strings Georgian (Mkhedruli); code, docs, commits English.
- `contracts.py` is not touched. Run `cd backend && uv run ruff check . && uv run pytest -q` before each commit.

## Files

- Create: `backend/tests/test_inspector_schema.py`, `backend/scripts/rehearse_inspector.py`
- Modify (only if the live rehearsal fails): `backend/src/daraji_backend/config.py`, `backend/src/daraji_backend/agent/llm.py` (`FallbackLLM`), `backend/.env.example`
- Modify (always): `docs/plans/ai/A01-providers-gemini-groq.md` (record the measured result and decision)

**Interfaces**
- Consumes: `VERDICT_SCHEMA`, `LLMInspector(llm, catalog_lookup, samples)`, `GroqLLM(model, api_key, vision_model, json_model)`, `Verdict`, `groq_llm(...)`/`resp(...)` helpers from `tests/test_llm_groq.py`.
- Produces: `strict_problems(schema) -> list[str]` (test helper), CLI `python -m scripts.rehearse_inspector --ok PATH --broken PATH [--samples N]` (exit 0 only if the ok photo gives `match/none` and the broken photo gives `damage=major` or `mismatch`, both valid `Verdict`s).

---

### Task 1: Offline guard for strict-mode compatibility

- [ ] **Step 1: Write the failing test** `backend/tests/test_inspector_schema.py`

```python
"""AI-08: the verdict schema fits Groq strict json_schema, and the vision request is built as documented (no network)."""

from __future__ import annotations

import json

from daraji_backend.agent.inspector import VERDICT_SCHEMA
from daraji_backend.agent.llm import GROQ_MAX_IMAGES
from daraji_backend.contracts import Verdict
from tests.test_llm_groq import groq_llm, resp

GOOD = {
    "product_match": "match",
    "damage": "none",
    "evidence_quality": "clear",
    "confidence": 0.93,
    "findings_ka": ["ნივთი მთელია"],
    "missing_evidence_ka": [],
}


def strict_problems(schema: dict, path: str = "$") -> list[str]:
    """Groq strict mode: every object lists all its properties in `required` and forbids extras."""
    problems: list[str] = []
    if schema.get("type") == "object":
        props = set(schema.get("properties", {}))
        if set(schema.get("required", [])) != props:
            problems.append(f"{path}: required != properties")
        if schema.get("additionalProperties") is not False:
            problems.append(f"{path}: additionalProperties must be false")
        for name, sub in schema.get("properties", {}).items():
            problems += strict_problems(sub, f"{path}.{name}")
    if schema.get("type") == "array":
        problems += strict_problems(schema["items"], f"{path}[]")
    return problems


def test_verdict_schema_is_strict_compatible():
    assert strict_problems(VERDICT_SCHEMA) == []


async def test_groq_vision_request_uses_vision_model_strict_schema_and_three_images():
    llm, comp = groq_llm([resp(content=json.dumps(GOOD))])
    out = await llm.json_from_images(
        system="s", prompt="p", images=[(b"x", "image/jpeg")] * 5, schema=VERDICT_SCHEMA
    )
    call = comp.calls[0]
    assert call["model"] == llm.vision_model
    assert call["response_format"]["json_schema"]["strict"] is True
    parts = call["messages"][1]["content"]
    assert sum(p["type"] == "image_url" for p in parts) == GROQ_MAX_IMAGES
    assert Verdict.model_validate(out).damage == "none"
```

- [ ] **Step 2: Run** `cd backend && uv run pytest -q tests/test_inspector_schema.py`. Expected: PASS already for both (the code exists); if the schema test fails, the failure message names the offending property: fix `VERDICT_SCHEMA` (all `required`, `additionalProperties: false`) and re-run. This task is a regression guard, so a first-run pass is the expected result.
- [ ] **Step 3: Commit** `git -c commit.gpgsign=false commit -m "Tests: Groq strict-schema guard for the Inspector verdict"`

### Task 2: Live rehearsal script

- [ ] **Step 1: Verify the facts before coding** (they change): open https://console.groq.com/docs/models and https://console.groq.com/docs/vision; confirm the current vision model id (`qwen/qwen3.8-27b`?), its status (preview/production), max images, and the base64 per-image limit (the research page says "check before relying", old limit 4 MB). Write the confirmed values at the top of the script docstring.
- [ ] **Step 2: Create `backend/scripts/rehearse_inspector.py`**

```python
"""AI-08: run real photos through the Groq vision model and the Inspector, print verdicts.

    uv run python -m scripts.rehearse_inspector --ok ~/photos/ok.jpg --broken ~/photos/broken.jpg --samples 3

Use real photographs (the files in backend/demo_assets are 25-byte markers for MockInspector, a vision
model rejects them). GROQ_API_KEY comes from backend/.env.local and is never printed.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from pathlib import Path

from daraji_backend.agent.inspector import LLMInspector
from daraji_backend.agent.llm import GroqLLM, LLMError
from daraji_backend.config import settings
from daraji_backend.orchestrator.service import InvalidVerdict
from scripts.check_llm import order_fixture  # shared Order builder, extracted in step 3


async def run(label: str, path: Path, samples: int, expect) -> bool:
    llm = GroqLLM(
        model=settings.groq_model,
        api_key=settings.GROQ_API_KEY,
        timeout=settings.LLM_CALL_TIMEOUT_S,
        vision_model=settings.groq_vision_model,
        json_model=settings.groq_classifier_model,
    )
    mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    t0 = time.perf_counter()
    try:
        v = await LLMInspector(llm, samples=samples).inspect(order_fixture(), [(path.read_bytes(), mime)])
    except (InvalidVerdict, LLMError) as exc:
        print(f"{label}: FAIL {type(exc).__name__}: {exc}")
        return False
    good = expect(v)
    print(f"{label}: {'OK' if good else 'UNEXPECTED'} {v.model_dump()} [{llm.vision_model} {time.perf_counter() - t0:.1f}s]")
    return good


async def main(a: argparse.Namespace) -> int:
    if not settings.GROQ_API_KEY:
        raise SystemExit("GROQ_API_KEY is empty: put it in backend/.env.local")
    ok = await run("ok", Path(a.ok), a.samples, lambda v: v.product_match == "match" and v.damage == "none")
    bad = await run("broken", Path(a.broken), a.samples, lambda v: v.damage == "major" or v.product_match == "mismatch")
    return 0 if ok and bad else 1


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ok", required=True)
    p.add_argument("--broken", required=True)
    p.add_argument("--samples", type=int, default=1)
    sys.exit(asyncio.run(main(p.parse_args())))
```

- [ ] **Step 3: Extract the Order builder.** In `scripts/check_llm.py` the `Order(...)` for check 2 is inline (lines ~92-118). Move it into `def order_fixture() -> Order` in the same file (no behavior change; `main` calls it) so the new script can import it. Run `uv run python -m scripts.check_llm --help` to confirm the module still imports.
- [ ] **Step 4: Run it live.** `cd backend && uv run python -m scripts.rehearse_inspector --ok <real ok photo> --broken <real broken photo> --samples 1`, then `--samples 3`. Record: model id, latency, whether strict mode accepted the schema (a 400 `invalid_request_error` mentioning `json_schema`/`strict` means rejection; the error text is mapped by `GroqLLM.map_error`).
- [ ] **Step 5: Decide by outcome.**
  - Both photos give valid verdicts as expected: write "Groq vision usable as a degraded backup" in `A01-providers-gemini-groq.md`, with model, latency and date. Done (skip Task 3). Remember AI-13: such a verdict can never capture.
  - Strict mode rejects the schema: first try the adjustments from the task text (already satisfied; try dropping `confidence` bounds, or request `json_object` in a one-off script call to compare). If a variant passes, change `VERDICT_SCHEMA` only if Gemini still passes (`scripts.check_llm` check 2) and `prompt_sha` change is accepted.
  - Wrong or inconsistent verdicts, or model unavailable: do Task 3.
- [ ] **Step 6: Commit** `git -c commit.gpgsign=false commit -m "Scripts: Inspector rehearsal on Groq vision"`

### Task 3 (only if Task 2 says "disable"): switch the vision fallback off

- [ ] **Step 1: Failing test** appended to `backend/tests/test_inspector_schema.py`

```python
import pytest

from daraji_backend.agent.llm import FallbackLLM, LLMUnavailable
from tests.test_llm_groq import FakeProvider


async def test_vision_fallback_off_never_calls_the_backup():
    primary = FakeProvider("gemini", "g", [LLMUnavailable("down")])
    backup = FakeProvider("groq", "q", [GOOD])
    llm = FallbackLLM(primary, backup, vision_fallback=False)
    with pytest.raises(LLMUnavailable):
        await llm.json_from_images(system="s", prompt="p", images=[(b"x", "image/jpeg")], schema=VERDICT_SCHEMA)
    assert backup.calls == 0
```

- [ ] **Step 2: Run** `uv run pytest -q tests/test_inspector_schema.py::test_vision_fallback_off_never_calls_the_backup`. Expected FAIL: `TypeError: FallbackLLM.__init__() got an unexpected keyword argument 'vision_fallback'`.
- [ ] **Step 3: Implement.** Read `FallbackLLM.__init__` and `_call` first (`llm.py` lines ~810-915). Add `vision_fallback: bool = True` to `__init__` (`self.vision_fallback = vision_fallback`); in `json_from_images` before `return await self._call(...)`:

```python
        if images and not self.vision_fallback:
            return await self.primary.json_from_images(**kw, max_tokens=max_tokens, effort=effort)  # errors reach the Inspector: fail closed
```

Add `LLM_VISION_FALLBACK: bool = True` to `Settings` (next to `LLM_FORCE_FALLBACK`), pass `vision_fallback=s.LLM_VISION_FALLBACK` in `make_llm`, document it in `backend/.env.example`. The classifier (no images) still falls back.
- [ ] **Step 4: Run** the new test, then the full suite. Expected PASS. Set `LLM_VISION_FALLBACK=false` in the demo `.env.local` notes in A01.
- [ ] **Step 5: Commit** `git -c commit.gpgsign=false commit -m "LLM: LLM_VISION_FALLBACK switch, Inspector fails closed without Groq vision"`

## Acceptance (TASKS.md)

- One real verdict returned by Groq vision and accepted by `Verdict.model_validate`, OR a written decision in `A01-providers-gemini-groq.md` to disable vision fallback (Task 3 done).

## Risks and open questions

- `qwen/qwen3.8-27b` is a preview model: it can be renamed or withdrawn; the rehearsal must be re-run on demo day (`scripts.rehearse_inspector`, 2 minutes).
- Free-tier TPM: a 2-photo inspection is about 4.1K tokens (2048 per image); `--samples 3` runs three requests at once and can hit 429 on the free plan. If so, rehearse with `--samples 1` and note it.
- Even a good rehearsal does not change money paths: AI-13 makes every non-primary verdict fail closed.
- Owner: Nika's `backend/` folder; no `contracts.py` or `settlement.py` change, so no Jaba review needed.
