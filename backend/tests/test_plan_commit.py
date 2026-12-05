"""AI-43: commit_plan after search; details, promo terms and reservations outside the plan are refused (flag on)."""

from __future__ import annotations

import json
from types import SimpleNamespace as NS

from daraji_backend.agent import session_store
from daraji_backend.agent.shopper import TOOLS, Session, Shopper, tools_for
from tests.test_shopper import ScriptedLLM, msg, tool


def results(llm) -> list[dict]:
    return [json.loads(r["content"]) for batch in llm.seen_results for r in batch]


def done(text="ok"):
    return msg(NS(type="text", text=text), stop="end_turn")


def test_commit_plan_is_offered_only_with_the_flag():
    assert "commit_plan" not in {t["name"] for t in TOOLS}
    names = [t["name"] for t in tools_for(plan_commit=True)]
    assert names.index("commit_plan") == names.index("search_products") + 1


async def test_reserve_outside_plan_is_refused_and_audited(h):
    h.service.s.AGENT_PLAN_COMMIT = True
    stock_before = h.cores["merchant_b"].catalog["B-105"]["real_stock"]
    llm = ScriptedLLM(
        [
            msg(tool("search_products", query="უსადენო ყურსასმენი", max_price=300)),
            msg(tool("commit_plan", candidates=[{"merchant_id": "merchant_a", "product_id": "A-101"}])),
            msg(tool("reserve", merchant_id="merchant_b", product_id="B-105")),  # injected redirect
            msg(tool("reserve", merchant_id="merchant_a", product_id="A-101")),  # planned: allowed
            done(),
        ]
    )
    out = await Shopper(h.service, llm).chat("s-plan", "მინდა უსადენო ყურსასმენი")
    r = results(llm)
    assert r[1] == {"ok": True, "plan": ["merchant_a:A-101"]}
    assert r[2]["ok"] is False and "plan" in r[2]["error"]
    assert r[3]["ok"] is True and r[3]["reservation_id"]
    assert h.cores["merchant_b"].catalog["B-105"]["real_stock"] == stock_before  # nothing reserved at B
    violations = [e for e in h.service.audit.entries() if e["action"] == "plan_violation"]
    assert len(violations) == 1 and violations[0]["detail"]["product_id"] == "B-105"
    assert {"type": "plan", "candidates": ["merchant_a:A-101"]} in out["events"]


async def test_details_before_commit_are_refused_without_merchant_text(h):
    h.service.s.AGENT_PLAN_COMMIT = True
    llm = ScriptedLLM(
        [
            msg(tool("search_products", query="ყურსასმენი")),
            msg(tool("get_product", merchant_id="merchant_b", product_id="B-104")),
            done(),
        ]
    )
    await Shopper(h.service, llm).chat("s-plan2", "ყურსასმენი")
    refused = results(llm)[1]
    assert refused["ok"] is False and "commit_plan" in refused["error"]
    assert "description" not in json.dumps(refused)


async def test_commit_accepts_only_seen_pairs_max_three_and_two_commits_per_turn(h):
    h.service.s.AGENT_PLAN_COMMIT = True
    shopper = Shopper(h.service, ScriptedLLM([]))
    s = shopper.session("s-plan3")
    s.seen = {f"merchant_a:A-10{i}": None for i in range(1, 5)}
    four = [{"merchant_id": "merchant_a", "product_id": f"A-10{i}"} for i in range(1, 5)]
    assert (await shopper._run_tool(s, "commit_plan", {"candidates": four}))["ok"] is False
    unseen = [{"merchant_id": "merchant_a", "product_id": "Z-999"}]
    assert "Z-999" in (await shopper._run_tool(s, "commit_plan", {"candidates": unseen}))["error"]
    one = [{"merchant_id": "merchant_a", "product_id": "A-101"}]
    assert (await shopper._run_tool(s, "commit_plan", {"candidates": one}))["ok"] is True
    assert (await shopper._run_tool(s, "commit_plan", {"candidates": four[1:3]}))["ok"] is True
    third = await shopper._run_tool(s, "commit_plan", {"candidates": one})
    assert third["ok"] is False and s.plan == ["merchant_a:A-102", "merchant_a:A-103"]
    assert any(e["action"] == "plan_rejected" for e in h.service.audit.entries())


async def test_promo_terms_only_for_planned_products(h):
    h.service.s.AGENT_PLAN_COMMIT = True
    shopper = Shopper(h.service, ScriptedLLM([]))
    s = shopper.session("s-plan5")
    s.seen = {"merchant_a:A-101": "PROMO-A", "merchant_b:B-104": "PROMO-B"}
    s.plan = ["merchant_a:A-101"]
    refused = await shopper._run_tool(s, "get_promo_terms", {"merchant_id": "merchant_b", "promo_id": "PROMO-B"})
    assert refused["ok"] is False
    assert shopper._plan_gate(s, "get_promo_terms", "merchant_a", promo_id="PROMO-A") is None


async def test_flag_off_keeps_old_behaviour(h):
    h.service.s.AGENT_PLAN_COMMIT = False
    llm = ScriptedLLM(
        [
            msg(tool("search_products", query="ყურსასმენი")),
            msg(tool("get_product", merchant_id="merchant_a", product_id="A-101")),
            msg(tool("commit_plan", candidates=[{"merchant_id": "merchant_a", "product_id": "A-101"}])),
            done(),
        ]
    )
    await Shopper(h.service, llm).chat("s-plan4", "ყურსასმენი")
    r = results(llm)
    assert r[1]["ok"] is True
    assert r[2]["ok"] is False and "არ არსებობს" in r[2]["error"]  # not offered, not callable
    assert not any(e["action"] == "plan_violation" for e in h.service.audit.entries())


def test_plan_and_seen_survive_a_restart():
    s = Session("x", seen={"merchant_a:A-101": "P1"}, plan=["merchant_a:A-101"], plan_commits=2)
    back = session_store.load(json.loads(json.dumps(session_store.dump(s))), Session)
    assert back.seen == {"merchant_a:A-101": "P1"} and back.plan == ["merchant_a:A-101"] and back.plan_commits == 0
