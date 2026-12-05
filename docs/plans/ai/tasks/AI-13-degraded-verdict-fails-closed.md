# AI-13 Vision verdicts from a non-primary model fail closed Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A verdict produced by anything other than the primary vision model (today: Groq after a Gemini failure) can never lead to `CAPTURED`, `PARTIAL_CAPTURED` or an automatic `RELEASED`: it asks for more photos or goes to `HUMAN_REVIEW`, and the audit trail shows provider and a `degraded` flag.

**Architecture:** `LLMInspector.inspect` (`agent/inspector.py`) runs `INSPECTOR_SAMPLES` parallel `_one` calls through `FallbackLLM.json_from_images`, so samples can come from different providers. Each sample returns `(Verdict, provider)`, the provider read from `agent.llm.last_call()` inside the sample's own task. If any provider differs from the primary (`self.llm.primary.provider`, else `self.llm.provider`), `fail_closed(verdict)` rewrites the aggregated verdict before it leaves the Inspector: "fine" and "minor" become `unclear` with confidence 0 (settlement then asks for more evidence, and after `MAX_EVIDENCE_ATTEMPTS` goes to a human); a defect or mismatch keeps its findings but gets confidence 0, so `settlement.decide` cannot auto-release (it needs `confidence >= min_confidence`) and sends it to a human. `last_meta` gains `degraded`, and `service._inspect` already merges `last_meta` into the audit `verdict` entry. `contracts.Verdict` and `settlement.py` stay unchanged; an optional backstop inside `settlement.decide` is Task 3.

**Tech Stack:** Python 3.11, pydantic v2, pytest-asyncio with the `h` harness (`tests/conftest.py`), Postgres test schema.

**Spec:** TASKS.md AI-13 (LLM-03); `docs/research/ai-agent/04-evals-observability-and-vision.md` section 5, rule "Fail closed for money-adjacent decisions".

## Global Constraints

- The LLM never moves money: only `settlement.decide` + `_execute` (deterministic code) do; this task only makes their input more conservative.
- `contracts.py` frozen (no `Verdict` field added); provider travels in `last_meta` and the audit entry.
- Provider-specific code stays in `agent/llm.py`; the Inspector only reads `last_call()`. Georgian strings in Mkhedruli.
- Task 3 touches `policy/settlement.py`: Jaba reviews it (acceptance criterion). Settlement stays pure (no I/O, no clock).
- `cd backend && uv run ruff check . && uv run pytest -q` before each commit (DB tests need `supabase start`).

## Files

- Modify: `backend/src/daraji_backend/agent/inspector.py` (`fail_closed`, `_one`, `inspect`), optional `backend/src/daraji_backend/policy/settlement.py`
- Test: `backend/tests/test_inspector_agreement.py` (extend), `backend/tests/scenarios/test_degraded_verdict.py` (new), optional `backend/tests/test_degraded_settlement.py`

**Interfaces**
- Produces: `fail_closed(verdict: Verdict) -> Verdict`; `LLMInspector._one(...) -> tuple[Verdict, str]`; `last_meta["degraded"]: bool`; optional `settlement.decide(..., degraded: bool = False)`.
- Consumes: `agent.llm.last_call() -> (provider, model)`, `FallbackLLM.primary`.

---

### Task 1: Pure `fail_closed` transform

- [ ] **Step 1: Failing tests** appended to `backend/tests/test_inspector_agreement.py` (uses the file's `OK`, `MAJOR`, `MINOR`, `WRONG`, `v`, `decide` helpers):

```python
from daraji_backend.agent.inspector import fail_closed


def test_fail_closed_turns_fine_and_minor_into_unclear_and_never_captures():
    for good in (v(OK), v(MINOR)):
        out = fail_closed(good)
        assert out.evidence_quality == "unclear" and out.confidence == 0.0
        assert decide(out) == "ask_more_evidence"  # attempt 1; attempt 3 would be human_review


def test_fail_closed_defect_goes_to_human_not_auto_release():
    for bad in (v(MAJOR), v(WRONG)):
        assert decide(bad) == "release"  # the same verdict from the primary would release
        out = fail_closed(bad)
        assert out.confidence == 0.0 and out.damage == bad.damage and out.product_match == bad.product_match
        assert decide(out) == "human_review"
```

- [ ] **Step 2: Run** `cd backend && uv run pytest -q tests/test_inspector_agreement.py -k fail_closed`. Expected FAIL: `ImportError: cannot import name 'fail_closed'`.
- [ ] **Step 3: Implement** in `agent/inspector.py` (above `LLMInspector`):

```python
DEGRADED_NOTE_KA = "შემოწმება სარეზერვო მოდელმა გააკეთა: ფულის ავტომატური გადაწყვეტილება არ ხდება"


def fail_closed(verdict: Verdict) -> Verdict:
    """A verdict from a non-primary model never leads to capture, discount or auto-release."""
    if verdict.evidence_quality == "clear" and verdict.product_match == "match" and verdict.damage in ("none", "minor"):
        return Verdict(
            product_match="cannot_tell",
            damage="cannot_tell",
            evidence_quality="unclear",
            confidence=0.0,
            findings_ka=verdict.findings_ka + [DEGRADED_NOTE_KA],
            missing_evidence_ka=verdict.missing_evidence_ka
            or ["გადაიღეთ ნივთი რამდენიმე კუთხიდან, კარგ შუქზე; საჭიროების შემთხვევაში საქმეს ადამიანი განიხილავს"],
        )
    return verdict.model_copy(update={"confidence": 0.0, "findings_ka": verdict.findings_ka + [DEGRADED_NOTE_KA]})
```

- [ ] **Step 4: Run** the two tests, expected PASS. Commit `git -c commit.gpgsign=false commit -m "Inspector: fail_closed transform for non-primary verdicts (AI-13)"`.

### Task 2: Provider per sample, `degraded` in meta, end-to-end scenario

- [ ] **Step 1: Failing tests** appended to `tests/test_inspector_agreement.py`:

```python
from types import SimpleNamespace as NS

from daraji_backend.agent import llm as llm_mod


class SwitchingLLM(QueueLLM):
    """Looks like FallbackLLM: has .primary, and sets the provider of each answer like _done() does."""

    def __init__(self, answers, providers):
        super().__init__(answers)
        self.primary = NS(provider="gemini")
        self.providers = list(providers)

    async def json_from_images(self, **kw):
        out = await super().json_from_images(**kw)
        llm_mod._LAST_CALL.set((self.providers.pop(0), "m"))
        return out


async def test_one_backup_sample_degrades_the_whole_inspection():
    insp = LLMInspector(SwitchingLLM([OK, OK, OK], ["gemini", "groq", "gemini"]), samples=3)
    verdict = await insp.inspect(_order(), [(b"jpg", "image/jpeg")])
    assert insp.last_meta["degraded"] is True and verdict.evidence_quality == "unclear" and verdict.confidence == 0.0


async def test_primary_only_is_not_degraded():
    insp = LLMInspector(SwitchingLLM([OK], ["gemini"]), samples=1)
    verdict = await insp.inspect(_order(), [(b"jpg", "image/jpeg")])
    assert insp.last_meta["degraded"] is False and verdict.confidence == 0.95
```

and `backend/tests/scenarios/test_degraded_verdict.py`:

```python
"""AI-13: a backup-model verdict never captures; the audit shows the provider."""

from __future__ import annotations

from types import SimpleNamespace as NS

from daraji_backend.agent import llm as llm_mod
from daraji_backend.agent.inspector import LLMInspector
from daraji_backend.contracts import OrderState as S

OK = {"product_match": "match", "damage": "none", "evidence_quality": "clear", "confidence": 0.97,
      "findings_ka": ["ნივთი მთელია"], "missing_evidence_ka": []}


class GroqAnswers:
    primary = NS(provider="gemini")
    provider, model = "gemini", "g"

    async def json_from_images(self, **_):
        llm_mod._LAST_CALL.set(("groq", "qwen"))
        return dict(OK)


async def test_backup_verdict_on_a_good_photo_never_captures(h):
    order = await h.held()
    await h.service.demo_deliver(order.order_id)
    h.service.inspector = LLMInspector(GroqAnswers(), samples=1)
    for n in range(3):  # three different photos: ask, ask, then a human
        res = await h.service.submit_photos(order.order_id, [(b"JPEG DARAJI:ok%d" % n, "image/jpeg")])
        assert res["order"].state != S.CAPTURED
    assert res["order"].state == S.HUMAN_REVIEW
    assert (await h.tbc_status(order.pay_id))["status"] == "WaitingConfirm"  # money still held
    verdict = next(e for e in h.service.audit.entries(order.order_id) if e["action"] == "verdict")
    assert verdict["detail"]["degraded"] is True and verdict["detail"]["provider"] in ("groq", "gemini")
```

- [ ] **Step 2: Run.** Expected FAIL: `KeyError: 'degraded'` (meta lacks the flag) or the order is `CAPTURED`.
- [ ] **Step 3: Implement** in `LLMInspector`: `_one` returns `(Verdict.model_validate(data), last_call()[0])`; in `inspect` split `results` into `answered = [r for r in results if isinstance(r, tuple)]` and `errors`; compute

```python
        primary = getattr(getattr(self.llm, "primary", None), "provider", None) or getattr(self.llm, "provider", None)
        degraded = any(p and primary and p != primary for _, p in answered)
        verdict, agreement = aggregate([v for v, _ in answered])
        if degraded:
            verdict = fail_closed(verdict)
```

and add `"degraded": degraded` and `"providers": sorted({p for _, p in answered})` to `last_meta`. Note in `_one`, clear the stale provider first (`_LAST_CALL.set(("", ""))` via a small `clear_last_call()` helper in `agent/llm.py`) so a fake or provider that never sets it cannot inherit a value from the parent context.
- [ ] **Step 4: Run** the scenario and `tests/test_inspector_agreement.py`, then the full suite. Expected PASS.
- [ ] **Step 5: Commit** `git -c commit.gpgsign=false commit -m "Inspector: degraded flag from per-sample provider; scenario and audit (AI-13)"`

### Task 3 (optional backstop, needs Jaba): settlement refuses degraded money moves

Defense in depth: even if some future code path hands settlement a clear "fine" verdict from a backup model, `decide` must not capture. Do this only after Jaba approves the `settlement.py` change.

- [ ] **Step 1: Failing test** `backend/tests/test_degraded_settlement.py`:

```python
import pytest

from daraji_backend.contracts import Verdict
from daraji_backend.policy import settlement

OK = Verdict(product_match="match", damage="none", evidence_quality="clear", confidence=0.95)
MAJOR = Verdict(product_match="match", damage="major", evidence_quality="clear", confidence=0.95)


@pytest.mark.parametrize("verdict,normal", [(OK, "capture_full"), (MAJOR, "release")])
def test_degraded_never_moves_money(verdict, normal):
    kw = dict(total=129, auto_refund_limit=300, attempt=1, fraud_signals=[])
    assert settlement.decide(verdict, **kw).kind == normal
    assert settlement.decide(verdict, degraded=True, **kw).kind == "human_review"
```

- [ ] **Step 2: Run.** Expected FAIL: `TypeError: decide() got an unexpected keyword argument 'degraded'`.
- [ ] **Step 3: Implement.** Rename the current `decide` to `_decide`; add a wrapper `decide(..., degraded: bool = False)` that calls `_decide(...)` and, when `degraded and action.kind in ("capture_full", "offer_discount", "release")`, returns `SettlementAction(kind="human_review", reasons_ka=["ვერდიქტი სარეზერვო მოდელისგანაა: თანხა ავტომატურად არ იძვრება", *action.reasons_ka])`. In `service.submit_photos` pass `degraded=bool(getattr(self.inspector, "last_meta", {}).get("degraded"))` (read under `self._lock`, right after `_inspect`).
- [ ] **Step 4: Run** full suite, commit `git -c commit.gpgsign=false commit -m "Settlement: degraded backstop (AI-13)"`.

## Acceptance (TASKS.md)

- Backup verdict never leads to `CAPTURED` (Task 1 unit tests, Task 2 scenario with three backup-model uploads ending in `HUMAN_REVIEW`).
- Audit shows provider (`verdict` entry: `provider`, `providers`, `degraded`).
- Reviewed by Jaba (required only if Task 3 is done; Task 1-2 do not touch `settlement.py`, which is a deviation from the TASKS.md file list, deliberate).

## Risks and open questions

- Another agent is implementing this now and the working tree already contains `fail_closed` and a `degraded` flag with the same design as Tasks 1-2; compare with `git diff backend/src/daraji_backend/agent/inspector.py` and keep their names. Verify two points in their code: `_one` must not read a stale `last_call()` inherited from the parent context (add `clear_last_call()` if absent), and `degraded` must be false when a plain `GeminiLLM` (no `.primary`) answers.
- `order.verdict` stores the rewritten verdict (confidence 0, unclear), not what the backup model said; the original is lost unless the audit entry keeps it. Consider adding `raw_verdict` to `last_meta` so the human console can show it.
- Decision for Jaba: does a degraded defect verdict go to a human (this plan) or only block capture? Blocking auto-release too is the safer reading of the research text.
- AI-08 decides whether Groq vision is usable at all; if `LLM_VISION_FALLBACK=false`, degraded verdicts never occur and this is the safety net.
- Owner: Nika's `backend/`; Jaba for Task 3.
