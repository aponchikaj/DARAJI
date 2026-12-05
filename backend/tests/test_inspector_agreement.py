"""Inspector: several samples, agreement gates the money paths (false capture is the costly error)."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from daraji_backend.agent.inspector import LLMInspector, aggregate
from daraji_backend.agent.llm import LLMError
from daraji_backend.contracts import CheckoutClaims, CheckoutItem, Order, OrderState, Verdict
from daraji_backend.orchestrator.service import InvalidVerdict
from daraji_backend.policy import settlement

OK = dict(product_match="match", damage="none", evidence_quality="clear", confidence=0.95)
MAJOR = dict(product_match="match", damage="major", evidence_quality="clear", confidence=0.9)
WRONG = dict(product_match="mismatch", damage="none", evidence_quality="clear", confidence=0.85)
MINOR = dict(product_match="match", damage="minor", evidence_quality="clear", confidence=0.9)


def v(d, **kw):
    return Verdict(**(d | kw))


def decide(verdict):
    return settlement.decide(verdict, total=129, auto_refund_limit=300, attempt=1, fraud_signals=[]).kind


def test_capture_only_when_every_sample_says_fine():
    verdict, label = aggregate([v(OK), v(OK, confidence=0.88), v(OK)])
    assert label == "fine 3/3" and verdict.confidence == 0.88
    assert decide(verdict) == "capture_full"


def test_one_dissent_blocks_capture_and_asks_for_more_photos():
    verdict, label = aggregate([v(OK), v(OK), v(MAJOR, findings_ka=["ბზარი"])])
    assert label == "disagree" and verdict.evidence_quality == "unclear"
    assert "ბზარი" in verdict.findings_ka
    assert decide(verdict) == "ask_more_evidence"


def test_majority_defect_releases():
    verdict, label = aggregate([v(MAJOR), v(MAJOR), v(OK)])
    assert label == "defect 2/3" and verdict.damage == "major"
    assert decide(verdict) == "release"


def test_majority_wrong_item_is_mismatch():
    verdict, _ = aggregate([v(WRONG), v(WRONG), v(MAJOR)])
    assert verdict.product_match == "mismatch"


def test_majority_minor_offers_discount_unless_someone_saw_severe_damage():
    verdict, label = aggregate([v(MINOR), v(MINOR), v(OK)])
    assert label == "minor 2/3" and decide(verdict) == "offer_discount"
    verdict, label = aggregate([v(MINOR), v(MINOR), v(MAJOR)])
    assert label == "disagree"


def test_single_sample_passes_through():
    verdict, label = aggregate([v(OK)])
    assert label == "single" and verdict == v(OK)


# --- LLMInspector with a fake LLM ----------------------------------------------------------


class QueueLLM:
    provider, model = "fake", "vision-1"

    def __init__(self, answers):
        self.answers = list(answers)

    async def json_from_images(self, **_):
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return dict(a, findings_ka=[], missing_evidence_ka=[])


def _order():
    now = datetime.now(UTC)
    claims = CheckoutClaims(
        checkout_id="CO-1",
        merchant_id="merchant_a",
        items=[CheckoutItem(product_id="A-101", name="Sonic S1", category="headphones", unit_price=129)],
        total=129,
        delivery_by=date(2026, 12, 9),
        reservation_id="R-1",
    )
    return Order(
        order_id="ORD-1",
        mandate_id="MND-1",
        state=OrderState.INSPECTING,
        merchant_id="merchant_a",
        checkout_id="CO-1",
        checkout_jwt="x",
        checkout=claims,
        total=129,
        created_at=now,
        updated_at=now,
    )


async def test_inspector_runs_n_samples_and_records_meta():
    insp = LLMInspector(QueueLLM([OK, OK, MAJOR]), samples=3)
    verdict = await insp.inspect(_order(), [(b"jpg", "image/jpeg")])
    assert verdict.evidence_quality == "unclear"
    assert insp.last_meta["agreement"] == "disagree" and insp.last_meta["samples"] == 3
    assert insp.last_meta["provider"] == "fake" and len(insp.last_meta["prompt_sha"]) == 12


async def test_a_failed_sample_makes_the_whole_inspection_invalid():
    insp = LLMInspector(QueueLLM([OK, LLMError("boom"), OK]), samples=3)
    with pytest.raises(InvalidVerdict):
        await insp.inspect(_order(), [(b"jpg", "image/jpeg")])


async def test_unexpected_errors_are_not_swallowed():
    insp = LLMInspector(QueueLLM([OK, KeyError("bug"), OK]), samples=3)
    with pytest.raises(KeyError):
        await insp.inspect(_order(), [(b"jpg", "image/jpeg")])


# --- AI-13: a verdict from the backup model never captures -----------------------------------


class BackupAnsweringLLM:
    """Looks like FallbackLLM(primary=gemini): every sample is answered by the backup (groq)."""

    provider = "fallback"
    primary = type("P", (), {"provider": "gemini"})()

    def __init__(self, answer, answered_by="groq"):
        self.answer, self.answered_by = answer, answered_by

    async def json_from_images(self, **_):
        from daraji_backend.agent.llm import _LAST_CALL

        _LAST_CALL.set((self.answered_by, "model-x"))
        return dict(self.answer, findings_ka=[], missing_evidence_ka=[])


@pytest.mark.parametrize("answer", [OK, MINOR])
async def test_backup_fine_or_minor_never_captures(answer):
    insp = LLMInspector(BackupAnsweringLLM(answer), samples=3)
    verdict = await insp.inspect(_order(), [(b"jpg", "image/jpeg")])
    assert insp.last_meta["degraded"] is True
    assert decide(verdict) == "ask_more_evidence"
    last_try = settlement.decide(verdict, total=129, auto_refund_limit=300, attempt=3, fraud_signals=[])
    assert last_try.kind == "human_review"


async def test_backup_defect_goes_to_a_human_not_auto_release():
    insp = LLMInspector(BackupAnsweringLLM(MAJOR), samples=3)
    verdict = await insp.inspect(_order(), [(b"jpg", "image/jpeg")])
    assert verdict.damage == "major" and verdict.confidence == 0.0
    assert decide(verdict) == "human_review"


async def test_primary_answers_are_not_degraded():
    insp = LLMInspector(BackupAnsweringLLM(OK, answered_by="gemini"), samples=3)
    verdict = await insp.inspect(_order(), [(b"jpg", "image/jpeg")])
    assert insp.last_meta["degraded"] is False and decide(verdict) == "capture_full"
