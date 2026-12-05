"""API surface on real processes (mock LLM, real MCP over HTTP, real TBC emulator). Tests share one stack and
run in file order; each one creates what it needs."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import time
import uuid

from tests.e2e.harness import BACKEND, Stack


def test_merchant_c_reachable_over_mcp_and_local(stack: Stack):
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    async def profile() -> dict:
        async with streamablehttp_client("http://localhost:8103/mcp") as (r, w, _):
            async with ClientSession(r, w) as s:
                await s.initialize()
                res = await s.call_tool("get_merchant_profile", {})
                d = res.structuredContent or json.loads(res.content[0].text)
                return d.get("result", d)

    d = asyncio.run(profile())
    assert (d["merchant_id"], d["local"]) == ("merchant_c", True)
    items = stack.api.get("/api/products/compare", params={"query": ""}).json()["items"]
    assert {i["product_id"] for i in items if i["merchant_id"] == "merchant_c"} >= {"C-101", "C-102"}


def test_research_b104_recommends_local_a105(stack: Stack):
    r = stack.api.get("/api/products/research", params={"merchant_id": "merchant_b", "product_id": "B-104"}).json()
    assert r["verdict"] == "switch_recommended"
    best, chosen = r["best"], r["chosen"]
    assert (best["merchant_id"], best["product_id"], best["match"]) == ("merchant_a", "A-105", "same")
    assert best["local"] is True and chosen["local"] is False
    assert best["model"] == chosen["model"] == "X200"
    assert chosen["claimed_discount_pct"] == 43 and chosen["discount_honest"] is False
    # local shops first: every local alternative is ranked before every non-local one
    locality = [a["local"] for a in r["alternatives"]]
    assert locality == sorted(locality, reverse=True)

    keep = stack.api.get("/api/products/research", params={"merchant_id": "merchant_a", "product_id": "A-105"})
    assert keep.json()["verdict"] == "keep" and keep.json()["best"] is None
    miss = stack.api.get("/api/products/research", params={"merchant_id": "merchant_a", "product_id": "NOPE"})
    assert miss.status_code == 404


def test_research_respects_mandate_budget(stack: Stack):
    mid = stack.mandate(max_amount=150)
    r = stack.api.get(
        "/api/products/research", params={"merchant_id": "merchant_b", "product_id": "B-104", "mandate_id": mid}
    ).json()
    # every alternative (or ineligible item) above 150 must be marked ineligible, never recommended
    for a in r["alternatives"]:
        assert a["effective_price"] <= 150 or not a["eligible"], a["product_id"]
    if r.get("best"):
        assert r["best"]["price"] <= 150


def test_product_and_promo_detail_are_sanitized(stack: Stack):
    b106 = stack.api.get("/api/products/merchant_b/B-106").json()
    assert b106["description_quarantined"] is True and "description" not in b106
    assert (b106["price"], b106["model"]) == (119.0, "X100")
    a105 = stack.api.get("/api/products/merchant_a/A-105").json()
    assert a105["description"] and "description_quarantined" not in a105
    assert stack.api.get("/api/products/merchant_x/A-105").status_code == 404
    assert stack.api.get("/api/products/merchant_a/NOPE").status_code == 404

    promo = stack.api.get("/api/products/merchant_a/promo/A-CASHBACK").json()
    assert {k: promo[k] for k in ("cashback_percent", "min_amount", "eligible_cards", "excluded_categories")} == {
        "cashback_percent": 5,
        "min_amount": 100,
        "eligible_cards": ["TBC"],
        "excluded_categories": [],
    }
    assert isinstance(promo["text"], str) and promo["valid_until"] == "2026-12-31"
    b = stack.api.get("/api/products/merchant_b/promo/BF-CASHBACK").json()
    assert b["excluded_categories"] == ["headphones"]
    assert stack.api.get("/api/products/merchant_a/promo/NOPE").status_code == 404


def test_photo_inspection_and_verify(stack: Stack):
    o = stack.buy("merchant_a", "A-101").json()
    oid = o["order_id"]
    stack.pay(o["pay_id"], order_id=oid, want="HELD")
    assert stack.api.get(f"/api/orders/{oid}/inspection").json()["verdict"] is None
    stack.api.post(f"/api/demo/orders/{oid}/deliver", json={}).raise_for_status()
    res = stack.photo(oid, "mock_ok.jpg").json()
    assert res["order"]["state"] == "CAPTURED"
    insp = stack.api.get(f"/api/orders/{oid}/inspection").json()
    assert insp["verdict"]["damage"] == "none" and insp["verdict"]["product_match"] == "match"
    assert (insp["degraded"], insp["samples"], insp["agreement"]) == (False, None, None)

    v = stack.api.get(f"/api/orders/{oid}/verify").json()
    assert v["ok"] is True and len(v["checks"]) == 13
    assert [c["id"] for c in v["checks"] if not c["ok"]] == []
    # tampered request: an order that does not exist
    assert stack.api.get("/api/orders/ORD-9999/verify").status_code == 404
    assert stack.api.get("/api/orders/ORD-9999/inspection").status_code == 404
    assert stack.api.get("/api/orders/..%2FORD-1001/verify").status_code == 404


def test_verify_on_released_and_declined_orders(stack: Stack):
    """Not only the happy path: a released hold and a declined card must still verify (no money moved wrongly)."""
    o = stack.buy("merchant_a", "A-104", mandate_id=stack.mandate()).json()  # 179 > 150 -> approval
    assert o["state"] == "APPROVAL_PENDING"
    pay_id = stack.api.post(f"/api/orders/{o['order_id']}/approve").json()["pay_id"]
    stack.pay(pay_id, "decline", order_id=o["order_id"], want="PAYMENT_FAILED")
    v = stack.api.get(f"/api/orders/{o['order_id']}/verify").json()
    assert [c["id"] for c in v["checks"] if not c["ok"]] == [], v


def test_kill_switch_open_admin(stack: Stack):
    h = stack.api.get("/api/health").json()
    assert (h["llm"], h["llm_status"], h["payments_enabled"], h["admin_open"]) == ("mock", None, True, True)
    before = stack.holds()
    assert stack.api.post("/api/admin/payments", json={"enabled": False, "reason": "e2e"}).json() == {
        "payments_enabled": False
    }
    try:
        assert stack.api.get("/api/health").json()["payments_enabled"] is False
        o = stack.buy("merchant_a", "A-101").json()
        assert o["state"] == "DENIED" and "K1" in o["decision"]["failed_rules"] and o["pay_id"] is None
        assert stack.holds() == before
        # an order already waiting for approval cannot slip through while payments are stopped
        pending = stack.buy("merchant_a", "A-104").json()
        r = stack.api.post(f"/api/orders/{pending['order_id']}/approve")
        assert stack.holds() == before, r.text
    finally:
        assert stack.api.post("/api/admin/payments", json={"enabled": True}).json() == {"payments_enabled": True}
    o = stack.buy("merchant_a", "A-101").json()
    assert o["state"] == "PAYMENT_CREATED"
    assert stack.holds() == before + 1
    actions = [e["action"] for e in stack.audit()["entries"]]
    assert "kill_switch_on" in actions and "kill_switch_off" in actions


def test_chat_routes_in_mock_mode(stack: Stack):
    api = stack.api
    assert api.post("/api/chat", json={"message": "გამარჯობა"}).status_code == 503
    assert api.post("/api/chat", json={"message": "ა" * 2001}).status_code == 422
    assert api.post("/api/chat", json={"message": "a" * 8001}).status_code == 422
    assert api.post("/api/chat", json={"message": "  " + "a" * 2000 + "  "}).status_code == 503
    assert api.post("/api/chat", json={"message": "hi", "session_id": "bad id!"}).status_code == 422
    assert api.post("/api/chat", json={"message": "hi", "session_id": "x" * 65}).status_code == 422
    assert api.post("/api/chat", json={"message": "   "}).status_code == 422
    assert api.post("/api/chat", json={"message": "hi", "lang": "fr"}).status_code == 422
    assert api.post("/api/chat", content=b"not json", headers={"content-type": "application/json"}).status_code == 422
    for path in ("/api/chat/demo/steps", "/api/chat/demo", "/api/chat/demo/events"):
        assert api.get(path, timeout=5).status_code == 503, path
    assert api.post("/api/chat/demo/reset").status_code == 503
    assert api.get("/api/chat/bad%20id/events").status_code == 422


def test_chat_rate_limit(stack: Stack):
    sid = f"rl-{uuid.uuid4().hex[:8]}"
    codes = [stack.api.post("/api/chat", json={"message": "x", "session_id": sid}).status_code for _ in range(3)]
    assert codes == [503, 503, 503]  # CHAT_RATE_PER_SESSION=3: counted even though the Shopper is off
    r = stack.api.post("/api/chat", json={"message": "x", "session_id": sid})
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1
    # invalid bodies are refused before the limiter: they must not consume a slot of a fresh session
    sid2 = f"rl-{uuid.uuid4().hex[:8]}"
    for _ in range(5):
        stack.api.post("/api/chat", json={"message": "   ", "session_id": sid2})
    assert stack.api.post("/api/chat", json={"message": "x", "session_id": sid2}).status_code == 503
    audited = [e for e in stack.audit()["entries"] if e["action"] == "rate_limited"]
    assert audited and all(sid not in json.dumps(e["detail"]) for e in audited)  # key is hashed


def test_llm_usage_and_cost_shapes(stack: Stack):
    u = stack.api.get("/api/llm/usage").json()
    assert sorted(u) == ["by", "hours", "since", "totals"] and u["by"] == [] and u["hours"] == 24
    assert sorted(u["totals"]) == ["calls", "cost_usd", "fallback_calls", "ok_calls", "tokens_in", "tokens_out"]
    assert stack.api.get("/api/llm/usage", params={"hours": 0}).status_code == 422
    assert stack.api.get("/api/llm/usage", params={"hours": 721}).status_code == 422
    c = stack.api.get("/api/chat/demo/cost").json()
    assert c == {"session_id": "demo", "calls": 0, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0}
    assert stack.api.get("/api/chat/bad%20id/cost").status_code == 422
    orders = stack.api.get("/api/orders").json()
    oc = stack.api.get(f"/api/orders/{orders[0]['order_id']}/cost").json()
    assert sorted(oc) == ["calls", "cost_usd", "order_id", "tokens_in", "tokens_out"]
    assert stack.api.get("/api/orders/ORD-9999/cost").status_code == 404


def test_audit_head_checkpoint(stack: Stack):
    deadline = time.monotonic() + 5
    while True:  # AUDIT_CHECKPOINT_EVERY_S=1 and a 1 s tick
        h = stack.api.get("/api/audit/head").json()
        if (h["checkpoint"] and h["checkpoint"]["seq"] == h["seq"]) or time.monotonic() > deadline:
            break
        time.sleep(0.3)
    assert h["checkpoint"] is not None, h
    assert h["checkpoint"]["seq"] <= h["seq"] and h["anchors_ok"] is True and h["problem"] is None
    entries = stack.audit()["entries"]
    assert h["hash"] == entries[-1]["hash"] and h["seq"] == entries[-1]["seq"]
    cp = next(e for e in entries if e["seq"] == h["checkpoint"]["seq"])
    assert cp["hash"] == h["checkpoint"]["head_hash"]


def test_schema_pins_match_running_servers(stack: Stack):
    r = subprocess.run(
        [sys.executable, "-m", "scripts.pin_merchant_tools", "--check", "--live"],
        cwd=BACKEND,
        env=stack.env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.count("/mcp matches") == 3, r.stdout


def test_demo_reset_clears_and_reanchors(stack: Stack):
    assert stack.api.get("/api/orders").json()  # earlier tests left orders
    head_before = stack.api.get("/api/audit/head").json()
    reset = stack.api.post("/api/demo/reset").json()
    assert reset["ok"] and reset["previous_schema"].startswith(stack.schema)
    assert stack.api.get("/api/orders").json() == []
    audit = stack.audit()
    assert audit["chain_ok"] is True
    first = audit["entries"][0]
    assert first["action"] == "demo_reset"
    assert first["detail"]["previous_last_hash"] == reset["previous_last_hash"]
    assert first["detail"]["previous_entries"] > head_before["seq"]  # demo_reset_to was appended before the switch
    head = stack.api.get("/api/audit/head").json()
    assert head["anchors_ok"] is True and head["seq"] < 5
    assert stack.api.get("/api/products/compare", params={"query": ""}).json()["blocked_merchants"] == []
    # numbering and the payment path start over
    o = stack.buy("merchant_a", "A-101").json()
    assert (o["order_id"], o["state"]) == ("ORD-1001", "PAYMENT_CREATED")
