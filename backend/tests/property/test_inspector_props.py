"""Property tests for agent/inspector.aggregate: money paths need agreement, output is valid and order-free."""

from __future__ import annotations

import itertools

from daraji_backend.agent.inspector import aggregate, is_fine
from daraji_backend.contracts import Verdict
from daraji_backend.policy.settlement import decide

from .gen import Gen, cases

FINDINGS = ["ნაკაწრი", "სხვა მოდელი", "ყუთი დაზიანებულია", "კარგ მდგომარეობაშია", ""]
MISSING = ["გადაიღეთ ახლოდან", "გადაიღეთ ყუთი", "სერიული ნომერი"]


def gen_verdict(g: Gen) -> Verdict:
    if g.random() < 0.35:  # bias toward the money paths: fine / minor / severe
        pm, dmg, eq = g.choice(
            [("match", "none", "clear"), ("match", "minor", "clear"), ("mismatch", "none", "clear"),
             ("match", "major", "clear"), ("cannot_tell", "major", "clear"), ("mismatch", "cannot_tell", "clear")]
        )  # fmt: skip
    else:
        pm = g.choice(["match", "mismatch", "cannot_tell"])
        dmg = g.choice(["none", "minor", "major", "cannot_tell"])
        eq = g.choice(["clear", "unclear"])
    return Verdict(
        product_match=pm,
        damage=dmg,
        evidence_quality=eq,
        confidence=g.choice([0.0, 1.0, 0.8, 0.79, round(g.random(), 3)]),
        findings_ka=g.sample(FINDINGS, k=g.randint(0, 2)),
        missing_evidence_ka=g.sample(MISSING, k=g.randint(0, 2)),
    )


def _decision(v: Verdict) -> tuple:
    return (v.product_match, v.damage, v.evidence_quality, v.confidence)


def _money(v: Verdict) -> str:
    return decide(v, total=100.0, auto_refund_limit=300.0, attempt=1, fraud_signals=[]).kind


def test_aggregate_output_is_valid_and_capture_needs_unanimity():
    for g in cases(8000, "aggregate"):
        samples = [gen_verdict(g) for _ in range(g.randint(1, 5))]
        v, label = aggregate(samples)
        Verdict.model_validate(v.model_dump())  # always a valid Verdict
        assert isinstance(label, str) and label, g.seed_str
        if len(samples) > 1:
            assert v.confidence == min(s.confidence for s in samples), g.seed_str
            assert set(v.findings_ka) == {f for s in samples for f in s.findings_ka}, g.seed_str
        if is_fine(v):  # the full-capture path (match, none, clear)
            assert all(is_fine(s) for s in samples), (g.seed_str, samples)
        if v.product_match == "match" and v.damage == "minor" and v.evidence_quality == "clear" and len(samples) > 1:
            n = len(samples)
            assert sum(is_fine(s) is False and s.damage == "minor" for s in samples) > n // 2, (g.seed_str, samples)
        if _money(v) == "capture_full":
            assert all(_money(s) == "capture_full" for s in samples), (g.seed_str, samples)


def test_aggregate_does_not_depend_on_sample_order():
    for g in cases(3000, "aggregate-perm"):
        samples = [gen_verdict(g) for _ in range(g.randint(2, 5))]
        base, base_label = aggregate(samples)
        perms = list(itertools.permutations(samples))
        for perm in g.sample(perms, k=min(len(perms), 6)):
            v, label = aggregate(list(perm))
            assert label == base_label, (g.seed_str, samples)
            assert _decision(v) == _decision(base), (g.seed_str, samples, base, v)
            assert set(v.findings_ka) == set(base.findings_ka), g.seed_str
            assert _money(v) == _money(base), (g.seed_str, samples)
            if label == "disagree":
                assert set(v.missing_evidence_ka) == set(base.missing_evidence_ka), g.seed_str
