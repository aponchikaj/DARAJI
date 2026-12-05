"""AI-21: prepare_checkout = reserve + create_checkout in one tool, offered only with AGENT_PREPARE_CHECKOUT."""

from __future__ import annotations

import json
from datetime import date, timedelta
from types import SimpleNamespace as NS

from daraji_backend.agent.shopper import TOOLS, Shopper, tools_for
from tests.test_shopper import ScriptedLLM, msg, tool


class RecordingLLM(ScriptedLLM):
    """ScriptedLLM that also records the tool names and system prompt offered on each call."""

    def __init__(self, steps):
        super().__init__(steps)
        self.offered: list[set[str]] = []
        self.systems: list[str] = []

    async def chat(self, *, system, messages, tools):
        self.offered.append({t["name"] for t in tools})
        self.systems.append(system)
        return await super().chat(system=system, messages=messages, tools=tools)


async def draft_and_sign(h, shopper):
    deadline = (date.today() + timedelta(days=5)).isoformat()
    shopper.llm.steps = [
        msg(
            tool(
                "propose_mandate",
                max_amount=300,
                categories=["headphones"],
                deadline=deadline,
                require_cashback=False,
                description_ka="ყურსასმენი 300 ლარამდე",
            )
        ),
        msg(NS(type="text", text="დაადასტურე"), stop="end_turn"),
    ]
    out = await shopper.chat("s1", "ყურსასმენი მინდა, 300 ლარამდე")
    h.service.confirm_mandate(out["events"][0]["mandate_id"])
    shopper.llm.seen_results.clear()


def purchase_from_checkout(llm_):
    res = json.loads(llm_.seen_results[-1][0]["content"])
    return msg(tool("request_purchase", checkout_id=res["checkout_id"]))


def test_default_offer_keeps_reserve_and_create_checkout():
    names = {t["name"] for t in TOOLS}
    assert {"reserve", "create_checkout"} <= names and "prepare_checkout" not in names
    on = {t["name"] for t in tools_for(prepare_checkout=True)}
    assert "prepare_checkout" in on and on.isdisjoint({"reserve", "create_checkout"})
    assert "request_purchase" in on and not any("pay" in n and n != "request_purchase" for n in on)


async def test_flag_off_prepare_checkout_is_not_callable(h):
    h.service.s.AGENT_PREPARE_CHECKOUT = False
    shopper = Shopper(h.service, RecordingLLM([]))
    await draft_and_sign(h, shopper)
    assert "prepare_checkout" not in shopper.llm.offered[0] and "reserve" in shopper.llm.offered[0]
    assert "checkout_რეჟიმი" not in shopper.llm.systems[0]
    res = await shopper._run_tool(
        shopper.session("s1"), "prepare_checkout", {"merchant_id": "merchant_a", "product_id": "A-101"}
    )
    assert res["ok"] is False and "არ არსებობს" in res["error"]


async def test_flag_on_happy_path_is_one_step_shorter(h):
    h.service.s.AGENT_PREPARE_CHECKOUT = True
    shopper = Shopper(h.service, RecordingLLM([]))
    await draft_and_sign(h, shopper)
    shopper.llm.steps = [
        msg(tool("search_products", query="უსადენო ყურსასმენი", max_price=300)),
        msg(tool("prepare_checkout", merchant_id="merchant_a", product_id="A-101")),
        purchase_from_checkout,
        msg(NS(type="text", text="ვიყიდე"), stop="end_turn"),
    ]
    out = await shopper.chat("s1", "მოძებნე და იყიდე")
    assert [s["tool"] for s in out["steps"]] == ["search_products", "prepare_checkout", "request_purchase"]
    assert next(e for e in out["events"] if e["type"] == "decision")["outcome"] == "ALLOW"
    result = json.loads(shopper.llm.seen_results[1][0]["content"])
    assert {"checkout_id", "total", "delivery_by", "items", "reservation_id"} <= set(result)
    assert "prepare_checkout" in shopper.llm.offered[-1] and "reserve" not in shopper.llm.offered[-1]
    assert "checkout_რეჟიმი" in shopper.llm.systems[-1]


async def test_flag_on_fake_stock_still_switches_merchant(h):
    h.service.s.AGENT_PREPARE_CHECKOUT = True
    shopper = Shopper(h.service, RecordingLLM([]))
    await draft_and_sign(h, shopper)
    shopper.llm.steps = [
        msg(tool("search_products", query="უსადენო ყურსასმენი", max_price=300)),
        msg(tool("prepare_checkout", merchant_id="merchant_b", product_id="B-104")),
        msg(tool("prepare_checkout", merchant_id="merchant_a", product_id="A-101")),
        purchase_from_checkout,
        msg(NS(type="text", text="B-ს მარაგი არ ჰქონდა; A-ში ვიყიდე."), stop="end_turn"),
    ]
    out = await shopper.chat("s1", "მოძებნე და იყიდე")
    assert any(e["type"] == "out_of_stock" for e in out["events"])
    assert any(e["action"] == "reserve_failed" for e in h.service.audit.entries())
    first = json.loads(shopper.llm.seen_results[1][0]["content"])
    assert first["ok"] is False and first["error"] == "OUT_OF_STOCK"
    assert next(e for e in out["events"] if e["type"] == "decision")["outcome"] == "ALLOW"
    labels = [s["result_ka"] for s in out["steps"] if s["tool"] == "prepare_checkout"]
    assert labels[0].startswith("მარაგი არ არის") and labels[1].startswith("დაჯავშნილია")


async def test_flag_on_old_tools_are_refused(h):
    h.service.s.AGENT_PREPARE_CHECKOUT = True
    shopper = Shopper(h.service, ScriptedLLM([]))
    res = await shopper._run_tool(
        shopper.session("s1"), "reserve", {"merchant_id": "merchant_a", "product_id": "A-101"}
    )
    assert res["ok"] is False and "არ არსებობს" in res["error"]


async def test_checkout_failure_after_reservation_keeps_reservation_id(h):
    h.service.s.AGENT_PREPARE_CHECKOUT = True
    shopper = Shopper(h.service, ScriptedLLM([]))
    await draft_and_sign(h, shopper)

    async def expired(s, merchant_id, reservation_id):
        return {"ok": False, "error": "RESERVATION_EXPIRED"}

    shopper._create_checkout = expired
    res = await shopper._run_tool(
        shopper.session("s1"), "prepare_checkout", {"merchant_id": "merchant_a", "product_id": "A-101"}
    )
    assert res["ok"] is False and res["stage"] == "create_checkout" and res["reservation_id"]


async def test_prepare_checkout_keeps_the_no_silent_switch_guard(h):
    """AI-87: research's best is not reserved without consent, also through prepare_checkout."""
    h.service.s.AGENT_PREPARE_CHECKOUT = True
    shopper = Shopper(h.service, ScriptedLLM([]))
    s = shopper.session("s1")
    s.research = {
        "chosen": ("merchant_b", "B-101"),
        "best": ("merchant_a", "A-101"),
        "verdict": "switch_recommended",
        "turn": s.turn,
        "chosen_model": "x",
        "best_model": "y",
    }
    s.user_text = "იყიდე ის რაც ავირჩიე"
    res = await shopper._run_tool(s, "prepare_checkout", {"merchant_id": "merchant_a", "product_id": "A-101"})
    assert res["ok"] is False and "ჰკითხე" in res["error"]
    assert any(e["action"] == "switch_needs_consent" for e in h.service.audit.entries())
