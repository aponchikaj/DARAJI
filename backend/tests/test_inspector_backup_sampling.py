"""Inspector on the backup model: one sample (Groq vision 429s on parallel calls, seen live), and a partial
outage on the backup still yields a fail-closed verdict instead of throwing the inspection away."""

from __future__ import annotations

import pytest

from daraji_backend.agent.inspector import LLMInspector
from daraji_backend.agent.llm import _LAST_CALL, LLMUnavailable
from daraji_backend.policy import settlement
from tests.test_inspector_agreement import OK, _order


class BackupLLM:
    """Looks like FallbackLLM(primary=gemini) with the backup answering."""

    provider = "fallback"
    primary = type("P", (), {"provider": "gemini"})()

    def __init__(self, answers, *, force=False, breaker_open=False):
        self.answers, self.force, self.breaker_open, self.calls = list(answers), force, breaker_open, 0

    async def json_from_images(self, **_):
        self.calls += 1
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        _LAST_CALL.set(("groq", "qwen/qwen3.8-27b"))
        return dict(a, findings_ka=[], missing_evidence_ka=[], visible_text=[])


@pytest.mark.parametrize("flags", [{"force": True}, {"breaker_open": True}])
async def test_backup_runs_a_single_sample(flags):
    llm = BackupLLM([OK, OK, OK], **flags)
    insp = LLMInspector(llm, samples=3)
    verdict = await insp.inspect(_order(), [(b"jpg", "image/jpeg")])
    assert llm.calls == 1
    assert settlement.decide(verdict, total=129, auto_refund_limit=300, attempt=1, fraud_signals=[]).kind != (
        "capture_full"
    )


async def test_partial_outage_on_the_backup_keeps_the_answered_sample_fail_closed():
    llm = BackupLLM([OK, LLMUnavailable("429"), LLMUnavailable("429")])
    insp = LLMInspector(llm, samples=3)
    verdict = await insp.inspect(_order(), [(b"jpg", "image/jpeg")])
    assert insp.last_meta["degraded"] is True
    assert settlement.decide(verdict, total=129, auto_refund_limit=300, attempt=1, fraud_signals=[]).kind in (
        "ask_more_evidence",
        "human_review",
    )


async def test_primary_still_needs_every_sample():
    from daraji_backend.orchestrator.service import InvalidVerdict

    class Primary(BackupLLM):
        async def json_from_images(self, **kw):
            self.calls += 1
            a = self.answers.pop(0)
            if isinstance(a, Exception):
                raise a
            _LAST_CALL.set(("gemini", "gemini-3.5-flash-lite"))
            return dict(a, findings_ka=[], missing_evidence_ka=[], visible_text=[])

    insp = LLMInspector(Primary([OK, OK, LLMUnavailable("503")]), samples=3)
    with pytest.raises(InvalidVerdict):
        await insp.inspect(_order(), [(b"jpg", "image/jpeg")])
