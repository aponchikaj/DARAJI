"""Verdict -> action. The Inspector only describes; this table decides what happens to the money."""

from __future__ import annotations

from daraji_backend.contracts import SettlementAction, Verdict

MAX_EVIDENCE_ATTEMPTS = 2
MIN_CONFIDENCE = 0.8  # default; INSPECTOR_MIN_CONFIDENCE overrides


def decide(
    verdict: Verdict,
    *,
    total: float,
    auto_refund_limit: float,
    attempt: int,
    fraud_signals: list[str],
    minor_discount_pct: float = 15.0,
    min_confidence: float = MIN_CONFIDENCE,
) -> SettlementAction:
    """attempt: number of the current inspection (from 1)."""
    if fraud_signals:
        return SettlementAction(
            kind="human_review",
            reasons_ka=["თაღლითობის სიგნალი: " + ", ".join(fraud_signals), "ავტომატური დაბრუნება გამორიცხულია"],
        )

    unclear = (
        verdict.evidence_quality == "unclear"
        or verdict.product_match == "cannot_tell"
        or verdict.damage == "cannot_tell"
    )
    if unclear:
        if attempt <= MAX_EVIDENCE_ATTEMPTS:
            return SettlementAction(
                kind="ask_more_evidence",
                reasons_ka=verdict.missing_evidence_ka or ["გადაიღეთ ნივთი უფრო ახლოდან და კარგ შუქზე"],
            )
        return SettlementAction(kind="human_review", reasons_ka=["ფოტოები მესამე მცდელობაზეც ბუნდოვანია"])

    if verdict.confidence < min_confidence and verdict.product_match == "match" and verdict.damage in ("none", "minor"):
        # the buyer complained and the model doubts its own "fine": never charge on a guess
        if attempt <= MAX_EVIDENCE_ATTEMPTS:
            return SettlementAction(
                kind="ask_more_evidence",
                reasons_ka=verdict.missing_evidence_ka or ["გადაიღეთ ნივთი რამდენიმე კუთხიდან, კარგ შუქზე"],
            )
        return SettlementAction(
            kind="human_review",
            reasons_ka=[
                f"Inspector-ის სიზუსტე {verdict.confidence:.2f} < {min_confidence}; ავტომატური ჩამოჭრა არ ხდება"
            ],
        )

    if verdict.product_match == "mismatch" or verdict.damage == "major":
        if verdict.confidence >= min_confidence and total <= auto_refund_limit:
            return SettlementAction(kind="release", reasons_ka=verdict.findings_ka or ["ნივთი არ შეესაბამება შეკვეთას"])
        why = (
            f"თანხა {total:.2f} ₾ ავტო-დაბრუნების ლიმიტს ({auto_refund_limit:.0f} ₾) აღემატება"
            if total > auto_refund_limit
            else f"Inspector-ის სიზუსტე {verdict.confidence:.2f} < {min_confidence}"
        )
        return SettlementAction(kind="human_review", reasons_ka=verdict.findings_ka + [why])

    if verdict.damage == "minor":
        amount = round(total * (1 - minor_discount_pct / 100), 2)
        return SettlementAction(
            kind="offer_discount",
            amount=amount,
            reasons_ka=verdict.findings_ka
            + [f"შეთავაზება: {minor_discount_pct:.0f}% ფასდაკლება, ჩამოიჭრება {amount:.2f} ₾"],
        )

    return SettlementAction(kind="capture_full", reasons_ka=["ნივთი რიგზეა"])
