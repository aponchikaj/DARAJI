"""Product research: same or equivalent product at other shops, local shops first, then the cheapest."""

from __future__ import annotations

import json
from datetime import date, timedelta
from types import SimpleNamespace as NS

from daraji_backend.agent.shopper import Shopper
from daraji_backend.orchestrator.research import Offer, rank, research_product, sort_key

TODAY = date(2026, 12, 5)


def offer(mid, pid, price, *, local=True, trusted=True, match="similar", delivery=2):
    return Offer(
        merchant_id=mid,
        merchant_name=mid,
        product_id=pid,
        name=pid,
        model=None,
        color=None,
        category="headphones",
        price=price,
        old_price=None,
        claimed_discount_pct=0,
        real_discount_pct=None,
        discount_honest=None,
        delivery_days=delivery,
        delivery_by=(TODAY + timedelta(days=delivery)).isoformat(),
        in_stock_claimed=True,
        effective_price=price,
        local=local,
        trusted=trusted,
        match=match,
    )


# --- ranking (pure) ------------------------------------------------------------------------


def test_local_shops_first_then_the_cheapest():
    abroad_cheap = offer("x", "abroad", 90, local=False)
    local_dear = offer("y", "local-dear", 120)
    local_cheap = offer("z", "local-cheap", 110)
    order = sorted([abroad_cheap, local_dear, local_cheap], key=sort_key)
    assert [o.product_id for o in order] == ["local-cheap", "local-dear", "abroad"]


def test_a_merchant_that_lied_ranks_last_even_if_local_and_cheap():
    liar = offer("x", "liar", 50, trusted=False)
    honest = offer("y", "honest", 150, local=False)
    assert sorted([liar, honest], key=sort_key)[0].product_id == "honest"


def test_same_model_beats_a_cheaper_similar_product_at_the_same_locality():
    same = offer("x", "same", 185, match="same")
    similar = offer("y", "similar", 129)
    assert sorted([similar, same], key=sort_key)[0].product_id == "same"


def test_keep_when_the_chosen_product_is_already_the_best():
    chosen = offer("a", "chosen", 100, match="chosen")
    result = rank(chosen, [offer("b", "dearer", 140)])
    assert result["verdict"] == "keep" and result["best"] is None


# --- research against the demo catalogs ---------------------------------------------------------


async def test_fake_discount_abroad_x200_gets_the_local_honest_x200(h):
    res = await research_product(h.service, "merchant_b", "B-104", today=TODAY)
    assert res["ok"] and res["verdict"] == "switch_recommended"
    best = res["best"]
    assert (best["merchant_id"], best["product_id"], best["match"]) == ("merchant_a", "A-105", "same")
    assert best["local"] is True and best["discount_honest"] is True and best["merchant_name"] == "მაღაზია A"
    assert res["chosen"]["discount_honest"] is False and res["chosen"]["local"] is False
    assert res["reasons_ka"][0] == "იგივე მოდელია"
    assert any("ადგილობრივი" in r for r in res["reasons_ka"])
    assert all("description" not in o for o in [res["chosen"], *res["alternatives"]])  # no merchant prose


async def test_local_honest_choice_is_kept(h):
    res = await research_product(h.service, "merchant_a", "A-105", today=TODAY)
    assert res["verdict"] == "keep"


async def test_mandate_limit_makes_offers_ineligible_and_finds_a_cheaper_equivalent(h):
    res = await research_product(h.service, "merchant_b", "B-104", max_amount=150, today=TODAY)
    assert res["chosen"]["eligible"] is False
    assert res["best"]["price"] <= 150 and res["best"]["merchant_id"] == "merchant_a"
    assert any(o["product_id"] == "A-105" for o in res["ineligible"])


async def test_blocked_merchant_is_never_offered(h):
    h.service.gateway.blocked_merchants.add("merchant_b")
    try:
        res = await research_product(h.service, "merchant_a", "A-101", today=TODAY)
        assert all(o["merchant_id"] != "merchant_b" for o in res["alternatives"])
    finally:
        h.service.gateway.blocked_merchants.discard("merchant_b")


async def test_api_route(h):
    r = await h.api.get("/api/products/research", params={"merchant_id": "merchant_b", "product_id": "B-104"})
    assert r.status_code == 200 and r.json()["best"]["product_id"] == "A-105"
    r = await h.api.get("/api/products/research", params={"merchant_id": "merchant_b", "product_id": "NOPE"})
    assert r.status_code == 404


# --- the agent tool ---------------------------------------------------------------------------


class ScriptLLM:
    provider, model = "fake", "fake-1"

    def __init__(self, steps):
        self.steps, self.calls = list(steps), []

    async def chat(self, *, system, messages, tools):
        self.calls.append(messages)
        return self.steps.pop(0)


async def test_agent_tool_emits_a_research_event_and_audit(h):
    tu = NS(
        type="tool_use", id="tu1", name="research_product", input={"merchant_id": "merchant_b", "product_id": "B-104"}
    )
    llm = ScriptLLM(
        [
            NS(content=[tu], stop_reason="tool_use"),
            NS(content=[NS(type="text", text="მაღაზია A-ში იგივე X200 იაფია")], stop_reason="end_turn"),
        ]
    )
    shopper = Shopper(h.service, llm)
    out = await shopper.chat("s-research", "X200 მომწონს მაღაზია B-დან")
    event = next(e for e in out["events"] if e["type"] == "product_research")
    assert event["verdict"] == "switch_recommended" and event["best"]["product_id"] == "A-105"
    result = json.loads(llm.calls[-1][-1]["content"][0]["content"])
    assert result["best"]["merchant_id"] == "merchant_a"
    assert out["steps"][0]["result_ka"].startswith("უკეთესი ვარიანტი")
    actions = [e["action"] for e in h.service.audit.entries(None)]
    assert "product_research" in actions
