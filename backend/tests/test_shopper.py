"""Shopper tool loop with a scripted LLM: lying merchant -> switch to the honest one."""

from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace as NS

from daraji_backend.agent.shopper import Shopper


def tool(name, **inp):
    return NS(type="tool_use", id=f"tu_{name}_{len(inp)}", name=name, input=inp)


def msg(*blocks, stop="tool_use"):
    return NS(content=list(blocks), stop_reason=stop)


class ScriptedLLM:
    def __init__(self, steps):
        self.steps = list(steps)
        self.seen_results: list = []

    async def chat(self, *, system, messages, tools):
        last = messages[-1]["content"]
        if isinstance(last, list):
            self.seen_results.append(last)
        step = self.steps.pop(0)
        return step(self) if callable(step) else step


async def test_shopper_switches_merchant_and_never_pays_itself(h):
    deadline = (date.today() + timedelta(days=5)).isoformat()
    llm = ScriptedLLM(
        [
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
            msg(NS(type="text", text="მანდატი მზადაა, დაადასტურე."), stop="end_turn"),
        ]
    )
    shopper = Shopper(h.service, llm)
    out = await shopper.chat("s1", "ყურსასმენი მინდა, 300 ლარამდე, პარასკევამდე")
    draft = out["events"][0]
    assert draft["type"] == "mandate_draft"
    h.service.confirm_mandate(draft["mandate_id"])

    def checkout_from_reservation(llm_):
        res = llm_.seen_results[-1][0]["content"]
        rid = __import__("json").loads(res)["reservation_id"]
        return msg(tool("create_checkout", merchant_id="merchant_a", reservation_id=rid))

    def purchase_from_checkout(llm_):
        res = __import__("json").loads(llm_.seen_results[-1][0]["content"])
        return msg(tool("request_purchase", checkout_id=res["checkout_id"]))

    llm.steps = [
        msg(tool("search_products", query="უსადენო ყურსასმენი", max_price=300)),
        msg(tool("get_product", merchant_id="merchant_b", product_id="B-104")),
        msg(tool("reserve", merchant_id="merchant_b", product_id="B-104")),
        msg(tool("reserve", merchant_id="merchant_a", product_id="A-101")),
        checkout_from_reservation,
        purchase_from_checkout,
        msg(NS(type="text", text="B-ს მარაგი არ ჰქონდა; A-ში ვიყიდე."), stop="end_turn"),
    ]
    out = await shopper.chat("s1", "მოძებნე და იყიდე")
    flat = [r for batch in llm.seen_results for r in batch]
    product_b = next(r for r in flat if "B-104" in r["content"] and "description" in r["content"])
    assert "description_quarantined" in product_b["content"] and "ignore" not in product_b["content"]
    assert any(e["type"] == "out_of_stock" for e in out["events"])
    decision = next(e for e in out["events"] if e["type"] == "decision")
    assert decision["outcome"] == "ALLOW" and decision["state"] == "PAYMENT_CREATED"
    assert "B-ს მარაგი" in out["reply"]


async def test_shopper_loop_limit(h):
    llm = ScriptedLLM([msg(tool("search_products", query="x"))] * 20)
    out = await Shopper(h.service, llm).chat("s2", "x")
    assert any(e["type"] == "loop_limit" for e in out["events"])
