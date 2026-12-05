"""Shared helpers for the stress tests: invariants, percentiles, settlement counters."""

from __future__ import annotations

from datetime import date, timedelta

from daraji_backend.contracts import MandateTerms
from daraji_backend.contracts import OrderState as S

TERMINAL = {S.CAPTURED, S.PARTIAL_CAPTURED, S.RELEASED, S.DENIED, S.PAYMENT_FAILED}
# TBC status an order state may show in the emulator once settled
TBC_FOR_STATE = {
    S.CAPTURED: {"Succeeded"},
    S.PARTIAL_CAPTURED: {"Succeeded"},
    S.RELEASED: {"Returned"},
    S.HELD: {"WaitingConfirm"},
    S.INSPECTING: {"WaitingConfirm"},
    S.HUMAN_REVIEW: {"WaitingConfirm"},
}


def mandate(h, *, max_amount: float = 300, auto_approve_limit: float = 150.0) -> str:
    terms = MandateTerms(
        max_amount=max_amount,
        categories=["headphones", "accessories"],
        deadline=date.today() + timedelta(days=5),
        auto_approve_limit=auto_approve_limit,
    )
    return h.service.confirm_mandate(h.service.propose_mandate(terms).mandate_id).mandate_id


def pct(values: list[float], p: float) -> float:
    """Nearest-rank percentile (p in 0..100)."""
    xs = sorted(values)
    if not xs:
        return 0.0
    k = max(0, min(len(xs) - 1, round(p / 100 * len(xs) + 0.5) - 1))
    return xs[k]


def assert_chain(h) -> list[dict]:
    """Full re-hash of the audit chain; seq strictly increasing and every row linked to the previous one."""
    ok, broken = h.service.audit.verify_chain(full=True)
    assert ok, f"audit chain broken at seq {broken}"
    rows, after = [], 0
    while True:
        page = h.service.audit.entries(None, limit=500, after_seq=after)
        rows += page
        if len(page) < 500:
            break
        after = page[-1]["seq"]
    seqs = [r["seq"] for r in rows]
    assert seqs == sorted(set(seqs)), "audit seq not strictly increasing"
    for prev, cur in zip(rows, rows[1:], strict=False):
        assert cur["prev_hash"] == prev["hash"], f"seq {cur['seq']} not linked to {prev['seq']}"
    return rows


def dangling_tool_use(messages: list[dict]) -> bool:
    """A tool_use whose id never gets a tool_result: every later provider call would be rejected."""
    used, answered = set(), set()
    for m in messages:
        c = m["content"]
        if isinstance(c, str):
            continue
        for b in c:
            kind = b.get("type") if isinstance(b, dict) else getattr(b, "type", None)
            if kind == "tool_use":
                used.add(b.get("id") if isinstance(b, dict) else b.id)
            elif kind == "tool_result":
                answered.add(b.get("tool_use_id") if isinstance(b, dict) else b.tool_use_id)
    return bool(used - answered)


class SettlementCounter:
    """Counts TBC completion/cancel calls per payId by wrapping the gateway's TBC client."""

    def __init__(self, h):
        self.calls: list[tuple[str, str]] = []
        tbc = h.service.gateway._tbc
        complete, cancel = tbc.complete, tbc.cancel

        async def counted_complete(pay_id, amount):
            self.calls.append(("complete", pay_id))
            return await complete(pay_id, amount)

        async def counted_cancel(pay_id, amount=None):
            self.calls.append(("cancel", pay_id))
            return await cancel(pay_id, amount)

        tbc.complete, tbc.cancel = counted_complete, counted_cancel

    def per_pay_id(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for _, pid in self.calls:
            out[pid] = out.get(pid, 0) + 1
        return out
