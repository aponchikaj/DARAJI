"""AI-87: the agent never silently switches to research's best; the user's own choice is never blocked."""

from __future__ import annotations

import json
from types import SimpleNamespace as NS

from daraji_backend.agent.shopper import Shopper, switch_consent

GUARD = "ჯერ მომხმარებელს ჰკითხე"
RESEARCH_B104 = ("research_product", {"merchant_id": "merchant_b", "product_id": "B-104"})
RESERVE_BEST = ("reserve", {"merchant_id": "merchant_a", "product_id": "A-105"})
RESERVE_CHOSEN = ("reserve", {"merchant_id": "merchant_b", "product_id": "B-104"})


class ScriptLLM:
    provider, model = "fake", "fake-1"

    def __init__(self, steps):
        self.steps, self.calls = list(steps), []

    async def chat(self, *, system, messages, tools):
        self.calls.append(messages)
        return self.steps.pop(0)


def tools_then_text(*calls, text="კარგი"):
    """One LLM step per tool call, then a final text answer."""
    steps = [
        NS(content=[NS(type="tool_use", id=f"tu{i}", name=name, input=args)], stop_reason="tool_use")
        for i, (name, args) in enumerate(calls)
    ]
    return [*steps, NS(content=[NS(type="text", text=text)], stop_reason="end_turn")]


def last_result(llm: ScriptLLM) -> dict:
    return json.loads(llm.calls[-1][-1]["content"][0]["content"])


def guard_audits(h) -> list[dict]:
    return [e for e in h.service.audit.entries(None) if e["action"] == "switch_needs_consent"]


async def test_silent_switch_is_refused_and_audited(h):
    llm = ScriptLLM(tools_then_text(RESEARCH_B104, RESERVE_BEST))
    await Shopper(h.service, llm).chat("g1", "X200 მომწონს მაღაზია B-დან, იყიდე")
    res = last_result(llm)
    assert res["ok"] is False and res["error"].startswith(GUARD) and "wait" in res["hint"]
    (entry,) = guard_audits(h)
    detail = entry.get("detail") or entry.get("payload") or entry
    assert "merchant_a:A-105" in json.dumps(detail, ensure_ascii=False)
    assert "merchant_b:B-104" in json.dumps(detail, ensure_ascii=False)


async def test_switch_allowed_when_the_same_turn_says_buy_the_best(h):
    llm = ScriptLLM(tools_then_text(RESEARCH_B104, RESERVE_BEST))
    await Shopper(h.service, llm).chat("g2", "X200 მაღაზია B-დან; თუ სხვაგან უკეთესია, იყიდე საუკეთესო")
    res = last_result(llm)
    assert res.get("ok") is not False and res.get("reservation_id"), res
    assert guard_audits(h) == []


async def test_switch_allowed_in_the_next_turn_after_yes(h):
    shopper = Shopper(
        h.service, ScriptLLM(tools_then_text(RESEARCH_B104, text="მაღაზია A-ში იგივე X200 იაფია. ავიღოთ?"))
    )
    await shopper.chat("g3", "X200 მომწონს მაღაზია B-დან")
    # next turn: the agent re-runs the research (same result keeps the turn it was shown in), then reserves best
    shopper.llm = llm = ScriptLLM(tools_then_text(RESEARCH_B104, RESERVE_BEST))
    await shopper.chat("g3", "კი, ავიღოთ")
    res = last_result(llm)
    assert res.get("ok") is not False and res.get("reservation_id"), res
    assert guard_audits(h) == []


async def test_yes_in_the_same_turn_as_the_research_or_with_a_no_is_not_consent(h):
    llm = ScriptLLM(tools_then_text(RESEARCH_B104, RESERVE_BEST))
    shopper = Shopper(h.service, llm)
    await shopper.chat("g4", "კი, X200 მაღაზია B-დან")
    assert last_result(llm)["error"].startswith(GUARD)
    shopper.llm = llm = ScriptLLM(tools_then_text(RESERVE_BEST))
    await shopper.chat("g4", "არა, ჩემი ავიღოთ")
    assert last_result(llm)["error"].startswith(GUARD)
    assert len(guard_audits(h)) == 2


async def test_reserving_the_chosen_product_is_never_blocked(h):
    llm = ScriptLLM(tools_then_text(RESEARCH_B104, RESERVE_CHOSEN))
    await Shopper(h.service, llm).chat("g5", "X200 მაღაზია B-დან")
    res = last_result(llm)
    assert not str(res.get("error", "")).startswith(GUARD)
    assert guard_audits(h) == []


async def test_researching_best_itself_does_not_clear_the_pending_offer(h):
    research_best = ("research_product", {"merchant_id": "merchant_a", "product_id": "A-105"})
    llm = ScriptLLM(tools_then_text(RESEARCH_B104, research_best, RESERVE_BEST))
    await Shopper(h.service, llm).chat("g6", "X200 მაღაზია B-დან")
    assert last_result(llm)["error"].startswith(GUARD)


async def test_no_research_leaves_reserve_unaffected(h):
    llm = ScriptLLM(tools_then_text(RESERVE_BEST))
    await Shopper(h.service, llm).chat("g7", "X200 მინდა")
    res = last_result(llm)
    assert res.get("reservation_id"), res
    assert guard_audits(h) == []


# --- the consent rule (pure) ------------------------------------------------------------


R = {
    "chosen": ("merchant_b", "B-104"),
    "best": ("merchant_a", "A-105"),
    "verdict": "switch_recommended",
    "turn": 1,
    "chosen_model": "X200",
    "best_model": "X200",
}


def test_consent_rule():
    def ok(text, turn=1, buy_best=False, r=R):
        return switch_consent(r, text.casefold(), turn, buy_best)

    assert ok("", buy_best=True)
    assert ok("a-105 მინდა") and ok("ავიღოთ მაღაზია A-დან") and ok("ok, shop A") and ok("Merchant A please")
    assert not ok("X200 მინდა")  # same model as the chosen one: not a choice between them
    assert ok("Z9 please", r={**R, "best_model": "Z9"})
    assert not ok("shop about prices")
    assert ok("დიახ", turn=2) and ok("თანახმა ვარ", turn=2) and ok("yes", turn=2)
    assert not ok("დიახ", turn=1) and not ok("კი", turn=3)
    assert not ok("no, ok", turn=2) and not ok("არა", turn=2) and not ok("კითხვა მაქვს", turn=2)
