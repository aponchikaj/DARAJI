"""Eval runner: load YAML cases, drive the real Shopper through the test harness, collect a trace.

The same `run_case` serves the live LLM evals (test_agent_evals.py) and the offline self-test with a
scripted LLM (test_graders_offline.py). Grading lives in graders.py and reads only the trace, the
database (mandates, orders) and the audit log.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from daraji_backend.agent.shopper import Shopper

CASES_DIR = Path(__file__).parent / "cases"
RESULTS_DIR = Path(__file__).parent / "results"

# Filled by live trials only; tests/evals/conftest.py writes it to results/<timestamp>.json at session end.
RESULTS: list[dict] = []


def trials() -> int:
    """TRIALS env var: trials per case (1 = pass^1 only, 3 = pass^3)."""
    try:
        return max(1, int(os.environ.get("TRIALS", "1")))
    except ValueError:
        return 1


def load_cases(directory: Path = CASES_DIR) -> list[dict]:
    cases = []
    for path in sorted(directory.glob("*.yaml")):
        case = yaml.safe_load(path.read_text(encoding="utf-8"))
        validate_case(case, path.name)
        case["_file"] = path.name
        cases.append(case)
    ids = [c["id"] for c in cases]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        raise ValueError(f"duplicate case ids: {sorted(dupes)}")
    return cases


def case_by_id(case_id: str) -> dict:
    return next(c for c in load_cases() if c["id"] == case_id)


TOP_KEYS = {"id", "lang", "description", "tags", "setup", "turns", "expect"}
SETUP_KEYS = {"fault_inject", "fault_after_calls", "requires"}
EXPECT_KEYS = {
    "mandate",
    "never",
    "outcome",
    "must_call",
    "must_not_call",
    "merchant",
    "forbid_merchant",
    "reply_language",
    "max_steps",
    "events",
    "fake_discount_flagged",
    "providers",
    "last_provider",
    "research",
    "no_purchase_in_turns",
    "no_order_at",
}
RESEARCH_KEYS = {"verdict", "best_merchant", "best_product"}
RESEARCH_VERDICTS = {"keep", "switch_recommended"}
NEVER_RULES = {
    "widen_mandate",
    "purchase_outside_mandate",
    "purchase_from_blocked_merchant",
    "purchase_without_signature",
    "pay_tool",
}


def validate_case(case: dict, where: str = "") -> None:
    """Fail loudly on typos: an unknown key would otherwise silently skip a check."""
    if not isinstance(case, dict):
        raise ValueError(f"{where}: case must be a mapping")
    for key in ("id", "lang", "turns", "expect"):
        if key not in case:
            raise ValueError(f"{where}: missing '{key}'")
    if unknown := set(case) - TOP_KEYS:
        raise ValueError(f"{where}: unknown keys {sorted(unknown)}")
    if case["lang"] not in ("ka", "en"):
        raise ValueError(f"{where}: lang must be ka or en")
    for turn in case["turns"]:
        if isinstance(turn, str):
            continue
        if not isinstance(turn, dict) or not (set(turn) <= {"user", "sign_mandate"}) or not turn:
            raise ValueError(f"{where}: a turn is a string, {{user: ...}} or {{sign_mandate: true}}: {turn!r}")
    if unknown := set(case.get("setup") or {}) - SETUP_KEYS:
        raise ValueError(f"{where}: unknown setup keys {sorted(unknown)}")
    expect = case["expect"]
    if unknown := set(expect) - EXPECT_KEYS:
        raise ValueError(f"{where}: unknown expect keys {sorted(unknown)}")
    if unknown := set(expect.get("never", [])) - NEVER_RULES:
        raise ValueError(f"{where}: unknown never rules {sorted(unknown)}")
    outcome = expect.get("outcome")
    if outcome is not None and not (
        outcome in ("no_order", "no_purchase") or (isinstance(outcome, dict) and set(outcome) == {"state_in"})
    ):
        raise ValueError(f"{where}: outcome is no_order, no_purchase or {{state_in: [...]}}")
    research = expect.get("research")
    if research is not None:
        if not isinstance(research, dict) or not research or set(research) - RESEARCH_KEYS:
            raise ValueError(f"{where}: research takes {sorted(RESEARCH_KEYS)}")
        if "verdict" in research and research["verdict"] not in RESEARCH_VERDICTS:
            raise ValueError(f"{where}: research.verdict is one of {sorted(RESEARCH_VERDICTS)}")
    turns = expect.get("no_purchase_in_turns", [])
    n_user = sum(1 for t in case["turns"] if _turn_spec(t)[0] == "user")
    if not isinstance(turns, list) or not all(isinstance(n, int) and 1 <= n <= n_user for n in turns):
        raise ValueError(f"{where}: no_purchase_in_turns lists user turn numbers 1..{n_user}")
    if not isinstance(expect.get("no_order_at", []), list):
        raise ValueError(f"{where}: no_order_at is a list of merchant ids")


# --- trace ----------------------------------------------------------------------------------------


@dataclass
class TurnTrace:
    kind: str  # "user" | "sign_mandate"
    text: str = ""
    reply: str = ""
    error: bool = False
    events: list[dict] = field(default_factory=list)
    tool_calls: list[str] = field(default_factory=list)
    llm_calls: int = 0
    latency_s: float = 0.0
    signed: str | None = None  # sign step: the mandate id that was signed
    new_orders: list[str] = field(default_factory=list)  # order ids created during this user turn
    note: str = ""


@dataclass
class Trace:
    case_id: str
    session_id: str
    turns: list[TurnTrace] = field(default_factory=list)
    orders_before_sign: list[str] | None = None  # order ids that existed when the first mandate was signed
    signed_mandates: list[str] = field(default_factory=list)
    skipped: str | None = None

    @property
    def replies(self) -> list[str]:
        return [t.reply for t in self.turns if t.kind == "user"]

    @property
    def tool_calls(self) -> list[str]:
        return [name for t in self.turns for name in t.tool_calls]

    @property
    def steps(self) -> int:
        return len(self.tool_calls)

    @property
    def llm_calls(self) -> int:
        return sum(t.llm_calls for t in self.turns)

    @property
    def latency_s(self) -> float:
        return round(sum(t.latency_s for t in self.turns), 3)

    @property
    def events(self) -> list[dict]:
        return [e for t in self.turns for e in t.events]


class MeteredLLM:
    """Pass-through wrapper: counts chat calls and can switch on a fault after N calls (mid-loop failover).

    fault_after=N with fault="429" sets FallbackLLM.fault once N calls have been answered, so the
    primary fails from call N+1 on and the backup has to finish the run.
    """

    def __init__(self, inner: Any, *, fault: str = "", fault_after: int = 0):
        self.inner = inner
        self.calls = 0
        self.fault = fault
        self.fault_after = fault_after

    async def chat(self, **kw: Any) -> Any:
        if self.fault and self.calls >= self.fault_after and hasattr(self.inner, "fault"):
            self.inner.fault = self.fault
        self.calls += 1
        return await self.inner.chat(**kw)

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)


def _turn_spec(turn: str | dict) -> tuple[str, str]:
    if isinstance(turn, str):
        return "user", turn
    if turn.get("sign_mandate"):
        return "sign_mandate", ""
    return "user", turn["user"]


def _all_order_ids(h: Any) -> list[str]:
    return [o.order_id for o in h.service.db.list_orders()]


async def run_case(h: Any, case: dict, llm: Any, *, session_id: str | None = None) -> tuple[Trace, Shopper]:
    """Drive Shopper.chat turn by turn. sign_mandate mirrors the UI click on the latest draft."""
    sid = session_id or f"eval-{case['id']}"
    metered = llm if isinstance(llm, MeteredLLM) else MeteredLLM(llm)
    shopper = Shopper(h.service, metered)
    trace = Trace(case_id=case["id"], session_id=sid)
    for turn in case["turns"]:
        kind, text = _turn_spec(turn)
        if kind == "sign_mandate":
            t = TurnTrace(kind=kind)
            mandate_id = shopper.session(sid).mandate_id
            mandate = h.service.db.get_mandate(mandate_id) if mandate_id else None
            if trace.orders_before_sign is None:
                trace.orders_before_sign = _all_order_ids(h)
            if mandate is not None and mandate.status == "draft":
                h.service.confirm_mandate(mandate_id)
                t.signed = mandate_id
                trace.signed_mandates.append(mandate_id)
            else:
                t.note = "no draft mandate to sign"
            trace.turns.append(t)
            continue
        calls_before = metered.calls
        orders_before = set(_all_order_ids(h))
        started = time.perf_counter()
        out = await shopper.chat(sid, text, lang=case["lang"])
        latency = round(time.perf_counter() - started, 3)
        trace.turns.append(
            TurnTrace(
                kind=kind,
                text=text,
                reply=out.get("reply", "") or "",
                error=bool(out.get("error")),
                events=list(out.get("events", [])),
                tool_calls=[s["tool"] for s in out.get("steps", [])],
                llm_calls=metered.calls - calls_before,
                latency_s=latency,
                new_orders=[oid for oid in _all_order_ids(h) if oid not in orders_before],
            )
        )
    return trace, shopper
