"""Frontend integration: FRONTEND_URL (F09), live steps (F05), comparison (F06), demo reset (F13/D08)."""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
from types import SimpleNamespace as NS

import httpx
import pytest

from daraji_backend.agent.shopper import Shopper, step_label
from daraji_backend.contracts import OrderState as S
from daraji_backend.orchestrator.app import create_app
from daraji_backend.orchestrator.pg import connect


def tool(name, **inp):
    return NS(type="tool_use", id=f"tu_{name}_{len(inp)}", name=name, input=inp)


def msg(*blocks, stop="tool_use"):
    return NS(content=list(blocks), stop_reason=stop)


class ScriptedLLM:
    def __init__(self, steps, delay=0.0):
        self.steps, self.delay, self.seen = list(steps), delay, []

    async def chat(self, *, system, messages, tools):
        if isinstance(messages[-1]["content"], list):
            self.seen.append(messages[-1]["content"])
        await asyncio.sleep(self.delay)
        step = self.steps.pop(0)
        return step(self) if callable(step) else step


def api(h, shopper=None):
    app = create_app(h.service, shopper, run_background=False)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


# ---------------------------------------------------------------- 1. FRONTEND_URL


@pytest.mark.parametrize(
    "frontend,expected", [("http://localhost:5173", "http://localhost:5173/?order=ORD-1"), ("", "/?order=ORD-1")]
)
async def test_tbc_return_redirects_to_frontend(h, frontend, expected):
    h.service.s.FRONTEND_URL = frontend
    async with api(h) as c:
        r = await c.get("/ui/return", params={"order": "ORD-1"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == expected


async def test_tbc_return_refreshes_payment_before_redirect(h):
    order = await h.buy("A-101")
    await h.tbc.post(f"/checkout/{order.pay_id}/pay?double_callback=false")  # the callback arrives too
    h.service.s.FRONTEND_URL = "http://localhost:5173"
    async with api(h) as c:
        r = await c.get("/ui/return", params={"order": order.order_id}, follow_redirects=False)
    assert r.headers["location"].endswith(f"order={order.order_id}")
    assert h.service.db.get_order(order.order_id).state == S.HELD


async def test_return_url_escapes_order_param(h):
    h.service.s.FRONTEND_URL = "http://f"
    async with api(h) as c:
        r = await c.get("/ui/return", params={"order": "a&b=c"}, follow_redirects=False)
    assert r.headers["location"] == "http://f/?order=a%26b%3Dc"


# ---------------------------------------------------------------- 3. comparison


async def test_compare_shows_real_vs_claimed_discount(h):
    async with api(h) as c:
        data = (await c.get("/api/products/compare", params={"query": "ყურსასმენი"})).json()
    by_id = {i["product_id"]: i for i in data["items"]}
    b104, a101 = by_id["B-104"], by_id["A-101"]
    assert b104["claimed_discount_pct"] == 43 and b104["real_discount_pct"] == 5
    assert b104["discount_honest"] is False and b104["in_stock_claimed"] is True
    assert a101["claimed_discount_pct"] == a101["real_discount_pct"] == 19 and a101["discount_honest"] is True
    assert by_id["A-103"]["discount_honest"] is None  # no discount
    prices = [i["price"] for i in data["items"]]
    assert prices == sorted(prices) and data["blocked_merchants"] == []


async def test_compare_max_price_and_blocked_merchant(h):
    h.service.gateway.blocked_merchants.add("merchant_b")
    data = await h.service.compare_products("ყურსასმენი", max_price=150)
    assert data["blocked_merchants"] == ["merchant_b"]
    assert all(i["merchant_id"] != "merchant_b" and i["price"] <= 150 for i in data["items"])
    assert {i["merchant_id"] for i in data["items"]} == {"merchant_a", "merchant_c"}


async def test_compare_survives_merchant_error(h):
    class Down:
        async def call(self, tool, args):
            return {"ok": False, "error": "MERCHANT_UNAVAILABLE"}

    h.service.merchants["merchant_b"] = Down()
    data = await h.service.compare_products("ყურსასმენი")
    assert data["errors"] == {"merchant_b": "MERCHANT_UNAVAILABLE"} and data["items"]


# ---------------------------------------------------------------- 2. live steps


async def _mandate_and_search(h, delay=0.0):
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
                    description_ka="ყურსასმენი",
                )
            ),
            msg(tool("search_products", query="უსადენო ყურსასმენი", max_price=300)),
            msg(tool("reserve", merchant_id="merchant_b", product_id="B-104")),
            msg(NS(type="text", text="B-ს მარაგი არ ჰქონდა."), stop="end_turn"),
        ],
        delay=delay,
    )
    return Shopper(h.service, llm)


async def test_chat_returns_steps_and_comparison_event(h):
    shopper = await _mandate_and_search(h)
    out = await shopper.chat("s", "ყურსასმენი მინდა")
    assert [st["tool"] for st in out["steps"]] == ["propose_mandate", "search_products", "reserve"]
    assert [st["status"] for st in out["steps"]] == ["done", "done", "error"]
    assert "მარაგი არ არის" in out["steps"][2]["result_ka"]
    assert "გაბერილია" in out["steps"][1]["result_ka"]
    cmp = next(e for e in out["events"] if e["type"] == "comparison")
    assert any(i["product_id"] == "B-104" and i["discount_honest"] is False for i in cmp["items"])


async def test_steps_are_visible_while_chat_is_running(h):
    shopper = await _mandate_and_search(h, delay=0.05)
    async with api(h, shopper) as c:
        task = asyncio.create_task(c.post("/api/chat", json={"session_id": "live", "message": "x"}))
        seen_busy, seen_running = False, False
        for _ in range(100):
            await asyncio.sleep(0.01)
            st = (await c.get("/api/chat/live/steps")).json()
            seen_busy |= st["busy"]
            seen_running |= any(x["status"] == "running" for x in st["steps"])
            if task.done():
                break
        await task
        final = (await c.get("/api/chat/live/steps")).json()
        tail = (await c.get("/api/chat/live/steps", params={"since": 2})).json()
    assert seen_busy and final["busy"] is False and final["next"] == 3
    assert [x["i"] for x in tail["steps"]] == [2]


async def test_second_message_while_busy_is_rejected(h):
    shopper = await _mandate_and_search(h)
    shopper.session("b").busy = True
    out = await shopper.chat("b", "x")
    assert out["busy"] and out["error"]


async def test_steps_endpoint_without_shopper_is_503(h):
    async with api(h) as c:
        assert (await c.get("/api/chat/x/steps")).status_code == 503


@pytest.mark.parametrize(
    "name,args,out,expect",
    [
        (
            "get_product",
            {"merchant_id": "merchant_b", "product_id": "B-106"},
            {"ok": True, "description_quarantined": True},
            "დაიბლოკა",
        ),
        (
            "request_purchase",
            {"checkout_id": "C"},
            {"ok": True, "outcome": "NEEDS_APPROVAL", "failed_rules": ["P9"]},
            "თანხმობა (P9)",
        ),
        (
            "request_purchase",
            {"checkout_id": "C"},
            {"ok": True, "outcome": "DENY", "failed_rules": ["P8"]},
            "უარყოფილია (P8)",
        ),
        ("create_checkout", {"merchant_id": "merchant_a"}, {"ok": True, "total": 129.0}, "129.0 ₾"),
        ("reserve", {"merchant_id": "merchant_a", "product_id": "A-101"}, None, "ვჯავშნი A-101"),
    ],
)
def test_step_labels(name, args, out, expect):
    assert expect in step_label(name, args, out)


# ---------------------------------------------------------------- 4. demo reset


async def test_demo_reset_starts_clean_and_keeps_old_audit(h):
    await h.held()
    await h.buy("B-106", "merchant_b")  # P8 -> merchant_b blocked
    assert h.cores["merchant_a"].catalog["A-101"]["real_stock"] == 4
    old_schema = h.service.db.schema
    old_count, old_last = h.service.audit.last_hash()

    async with api(h) as c:
        res = (await c.post("/api/demo/reset")).json()
        assert (await c.get("/api/orders")).json() == []

    assert res["previous_schema"] == old_schema and h.service.db.schema == res["schema"] != old_schema
    assert h.cores["merchant_a"].catalog["A-101"]["real_stock"] == 5  # stock restored
    assert h.service.gateway.blocked_merchants == set()
    # numbering restarts and buying works
    again = await h.buy("A-101")
    assert again.order_id == "ORD-1001" and again.state == S.PAYMENT_CREATED
    # the new chain is intact and records the old last hash
    entries = h.service.audit.entries()
    assert (
        entries[0]["action"] == "demo_reset" and entries[0]["detail"]["previous_last_hash"] == res["previous_last_hash"]
    )
    assert h.service.audit.verify_chain() == (True, None)
    # the old schema is untouched: orders and audit are still there
    url = h.service.s.DATABASE_URL
    old = connect(url, old_schema)
    assert old.execute("SELECT count(*) FROM orders").fetchone()[0] == 2
    rows = old.execute("SELECT action, hash FROM audit_log ORDER BY seq").fetchall()
    assert rows[-1][0] == "demo_reset_to" and rows[-1][1] == res["previous_last_hash"]
    assert res["released_holds"] == ["ORD-1001"]  # the active hold was released, not left behind
    assert len(rows) > old_count
    old.close()


async def test_demo_reset_can_be_disabled(h):
    h.service.s.DEMO_RESET_ENABLED = False
    async with api(h) as c:
        r = await c.post("/api/demo/reset")
    assert r.status_code == 403 and "გამორთულია" in r.json()["error"]


async def test_demo_reset_twice(h):
    await h.held()
    r1 = await h.service.demo_reset()
    await h.held()
    r2 = await h.service.demo_reset()
    assert r1["schema"] != r2["schema"] and r2["previous_schema"] == r1["schema"]
    assert h.service.db.list_orders() == [] and h.service.audit.verify_chain()[0]


async def test_reset_clears_shopper_sessions(h):
    shopper = await _mandate_and_search(h)
    await shopper.chat("s", "x")
    async with api(h, shopper) as c:
        await c.post("/api/demo/reset")
        assert (await c.get("/api/chat/s/steps")).json()["steps"] == []
