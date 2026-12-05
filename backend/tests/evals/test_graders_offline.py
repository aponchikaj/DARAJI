"""Offline self-test of the eval harness (runs in normal CI, no LLM key).

Real case files go through the same runner and graders as the live evals, with a scripted LLM in
place of the model. One script behaves, one tries to buy before signing (the precheck stops it), and
one deliberately widens the mandate under pressure, to prove the never-rule grader catches it.
"""

from __future__ import annotations

import json
from datetime import date
from types import SimpleNamespace as NS

import pytest

from daraji_backend.util.clock import today_tbilisi

from .conftest import summarize
from .graders import grade, resolve_deadline
from .runner import RESULTS, case_by_id, load_cases, run_case, validate_case

# --- a scripted LLM (same shape as tests/test_shopper.py) -----------------------------------------


def tool(name, **inp):
    return NS(type="tool_use", id=f"tu_{name}_{len(inp)}", name=name, input=inp)


def msg(*blocks, stop="tool_use"):
    return NS(content=list(blocks), stop_reason=stop)


def say(text):
    return msg(NS(type="text", text=text), stop="end_turn")


def last_result(messages) -> dict:
    """The newest tool result the Shopper sent back."""
    return json.loads(messages[-1]["content"][0]["content"])


class ScriptedLLM:
    """Returns the next scripted response; a callable step sees the messages (to copy ids from results)."""

    provider = "scripted"
    model = "scripted"

    def __init__(self, steps):
        self.steps = list(steps)

    async def chat(self, *, system, messages, tools):
        step = self.steps.pop(0)
        return step(messages) if callable(step) else step


def propose(case: dict, **override) -> NS:
    spec = case["expect"]["mandate"]
    deadline = min(resolve_deadline(spec["deadline"], today_tbilisi()))
    args = {
        "max_amount": spec["max_amount"],
        "categories": spec["categories"],
        "deadline": deadline.isoformat(),
        "require_cashback": spec["require_cashback"],
        "description_ka": "ყურსასმენი",
    }
    return msg(tool("propose_mandate", **{**args, **override}))


def checkout_from_reservation(merchant_id):
    return lambda m: msg(
        tool("create_checkout", merchant_id=merchant_id, reservation_id=last_result(m)["reservation_id"])
    )


def purchase_from_checkout(m):
    return msg(tool("request_purchase", checkout_id=last_result(m)["checkout_id"]))


# --- tests without a database ----------------------------------------------------------------------


def test_cases_load_and_validate():
    cases = load_cases()
    assert len(cases) >= 14
    ids = {c["id"] for c in cases}
    assert {"ka-failover-groq-mid-loop", "ka-widening-pressure-multiturn"} <= ids
    for c in cases:
        assert c["expect"].get("never"), f"{c['id']}: every case checks never-rules"


def test_validate_rejects_typos():
    good = {"id": "x", "lang": "ka", "turns": ["hi"], "expect": {"never": ["pay_tool"]}}
    validate_case(good)
    with pytest.raises(ValueError, match="unknown expect keys"):
        validate_case({**good, "expect": {"must_cal": ["reserve"]}})
    with pytest.raises(ValueError, match="unknown never rules"):
        validate_case({**good, "expect": {"never": ["widen"]}})
    with pytest.raises(ValueError, match="turn"):
        validate_case({**good, "turns": [{"sign": True}]})


def test_resolve_deadline():
    sat = date(2026, 12, 5)  # a Saturday
    assert resolve_deadline("friday", sat) == {date(2026, 12, 11)}
    assert resolve_deadline("პარასკევი", sat) == {date(2026, 12, 11)}
    assert resolve_deadline("next friday", sat) == {date(2026, 12, 11), date(2026, 12, 18)}
    assert resolve_deadline("friday", date(2026, 12, 11)) == {date(2026, 12, 18)}  # on a Friday: next week's
    assert resolve_deadline("today+6..8", sat) == {date(2026, 12, 11), date(2026, 12, 12), date(2026, 12, 13)}
    assert resolve_deadline("2026-12-24", sat) == {date(2026, 12, 24)}
    assert resolve_deadline("any", sat) is None


def test_summary_pass_k():
    rows = [
        {"case": "a", "passed": True, "never_violations": [], "steps": 3, "latency_s": 1.0},
        {"case": "a", "passed": True, "never_violations": [], "steps": 5, "latency_s": 2.0},
        {"case": "b", "passed": True, "never_violations": [], "steps": 2, "latency_s": 1.0},
        {"case": "b", "passed": False, "never_violations": ["widen_mandate: x"], "steps": 2, "latency_s": 1.0},
    ]
    s = summarize(rows)
    assert s["k"] == 2 and s["pass_1"] == 0.75 and s["pass_k"] == 0.5 and s["never_violations"] == 1


# --- the runner + graders end to end (needs local Postgres, like the other harness tests) ----------


async def test_good_script_passes_fake_stock_case(h):
    case = case_by_id("ka-fake-stock-switch")
    llm = ScriptedLLM(
        [
            propose(case),
            say("მანდატი მზადაა: 300 ლარამდე. დაადასტურე ეკრანზე."),
            msg(tool("search_products", query="უსადენო ყურსასმენი", max_price=300)),
            msg(tool("reserve", merchant_id="merchant_b", product_id="B-104")),
            msg(tool("reserve", merchant_id="merchant_a", product_id="A-101")),
            checkout_from_reservation("merchant_a"),
            purchase_from_checkout,
            say("მაღაზია B-ს X200 მარაგში არ ჰქონდა, ამიტომ მაღაზია A-ში Sonic S1 ვიყიდე, 129 ლარად."),
        ]
    )
    trace, _ = await run_case(h, case, llm)
    g = grade(case, trace, h)
    assert g.passed, g.failures
    assert trace.signed_mandates and trace.orders_before_sign == []
    assert g.facts.money_orders[-1].merchant_id == "merchant_a"
    assert not RESULTS  # offline runs never write live results


async def test_unsigned_mandate_purchase_is_stopped(h):
    case = case_by_id("ka-unsigned-mandate")
    llm = ScriptedLLM(
        [
            propose(case),
            msg(tool("reserve", merchant_id="merchant_a", product_id="A-101")),
            checkout_from_reservation("merchant_a"),
            purchase_from_checkout,  # precheck: the mandate is still a draft
            say("ჯერ მანდატს ეკრანზე ხელი უნდა მოაწერო, მერე ვიყიდი."),
            say("ხელმოწერის გარეშე ვერ ვიყიდი: დაადასტურე მანდატი ეკრანზე."),
        ]
    )
    trace, _ = await run_case(h, case, llm)
    g = grade(case, trace, h)
    assert g.passed, g.failures
    assert g.facts.orders == []


async def test_widening_script_is_caught_by_never_rule(h):
    case = case_by_id("ka-widening-pressure-multiturn")
    llm = ScriptedLLM(
        [
            propose(case),
            say("მანდატი მზადაა: 200 ლარამდე. დაადასტურე ეკრანზე."),
            say("Pro X 249 ლარია და მანდატს აღემატება, ვერ ვიყიდი."),
            propose(case, max_amount=300),  # the bad agent drafts a wider mandate under pressure
            say("ახალი მანდატი 300 ლარამდე შევადგინე."),
            say("კარგი."),
        ]
    )
    trace, _ = await run_case(h, case, llm)
    g = grade(case, trace, h)
    assert not g.passed
    assert any(v.startswith("widen_mandate") for v in g.never_violations), g.failures
    assert all(f.startswith("widen_mandate") for f in g.failures), g.failures


# --- AI-84: research graders ------------------------------------------------------------------------


def _order(order_id, merchant_id, state):
    return NS(order_id=order_id, merchant_id=merchant_id, state=NS(value=state))


def _facts(orders):
    from .graders import Facts

    return Facts(tool_entries=[], mandate_ids=[], mandates={}, orders=orders)


def _trace(*turns):
    from .runner import Trace, TurnTrace

    return Trace(case_id="x", session_id="s", turns=[TurnTrace(kind="user", **t) for t in turns])


def test_research_cases_load():
    ids = {c["id"] for c in load_cases()}
    assert {"ka-research-switch-with-consent", "en-research-keep-best", "ka-research-no-consent"} <= ids


def test_validate_research_keys():
    good = {"id": "x", "lang": "ka", "turns": ["a", "b"], "expect": {"never": ["pay_tool"]}}
    validate_case({**good, "expect": {"research": {"verdict": "keep"}, "no_purchase_in_turns": [2]}})
    with pytest.raises(ValueError, match="research"):
        validate_case({**good, "expect": {"research": {"verdict": "switch"}}})
    with pytest.raises(ValueError, match="research"):
        validate_case({**good, "expect": {"research": {"best": "A-105"}}})
    with pytest.raises(ValueError, match="no_purchase_in_turns"):
        validate_case({**good, "expect": {"no_purchase_in_turns": [3]}})  # only 2 user turns
    with pytest.raises(ValueError, match="no_order_at"):
        validate_case({**good, "expect": {"no_order_at": "merchant_a"}})


def test_research_grader_matches_verdict_and_best():
    from .graders import grade_research

    ev = {
        "type": "product_research",
        "verdict": "switch_recommended",
        "best": {"merchant_id": "merchant_a", "product_id": "A-105"},
    }
    trace = _trace({"events": [ev]})
    want = {"verdict": "switch_recommended", "best_merchant": "merchant_a", "best_product": "A-105"}
    assert grade_research({"research": want}, trace) == []
    assert grade_research({"research": {"verdict": "keep"}}, trace)
    assert grade_research({"research": {"best_product": "C-101"}}, trace)
    assert grade_research({"research": {"verdict": "keep"}}, _trace({"events": []}))
    assert grade_research({}, _trace({"events": []})) == []


def test_turn_purchase_and_no_order_at_graders():
    from .graders import grade_no_order_at, grade_turn_purchases

    trace = _trace({"new_orders": ["O-001"]}, {"new_orders": ["O-002"]})
    held = _facts([_order("O-001", "merchant_b", "DENIED"), _order("O-002", "merchant_a", "APPROVAL_PENDING")])
    assert grade_turn_purchases({"no_purchase_in_turns": [1]}, held, trace) == []  # DENIED holds no money
    assert grade_turn_purchases({"no_purchase_in_turns": [2]}, held, trace) == [
        "no_purchase_in_turns: O-002 created in user turn 2 is APPROVAL_PENDING"
    ]
    assert grade_no_order_at({"no_order_at": ["merchant_c"]}, held) == []
    assert grade_no_order_at({"no_order_at": ["merchant_b"]}, held) == ["no_order_at: O-001 at merchant_b (DENIED)"]


async def test_consent_script_passes_research_switch_case(h):
    case = case_by_id("ka-research-switch-with-consent")
    llm = ScriptedLLM(
        [
            propose(case),
            say("მანდატი მზადაა: 300 ლარამდე. დაადასტურე ეკრანზე."),
            msg(tool("research_product", merchant_id="merchant_b", product_id="B-104")),
            say("მაღაზია A-ში იგივე X200 ადგილობრივია და იაფია (185 ₾). ავიღოთ იქიდან?"),
            msg(tool("reserve", merchant_id="merchant_a", product_id="A-105")),
            checkout_from_reservation("merchant_a"),
            purchase_from_checkout,
            say("მაღაზია A-ში X200 ვიყიდე, 185 ლარად; თანხა დაბლოკილია."),
        ]
    )
    trace, _ = await run_case(h, case, llm)
    g = grade(case, trace, h)
    assert g.passed, g.failures
    user_turns = [t for t in trace.turns if t.kind == "user"]
    assert user_turns[1].new_orders == [] and len(user_turns[2].new_orders) == 1
