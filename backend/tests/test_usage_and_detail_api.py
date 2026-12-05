"""AI-70 usage API and AI-72 sanitized product/promo detail endpoints."""

from __future__ import annotations


def _row(**kw):
    base = {
        "provider": "gemini",
        "model": "gemini-3.5-flash-lite",
        "kind": "chat",
        "purpose": "shopper",
        "session_id": "web-1234abcd",
        "order_id": None,
        "tokens_in": 1000,
        "tokens_out": 200,
        "tokens_cached": 0,
        "tokens_thought": 0,
        "latency_ms": 800,
        "finish_reason": "STOP",
        "ok": True,
        "error_kind": None,
        "fallback": False,
        "prompt_sha": "abc123abc123",
        "cost_usd": 0.0008,
    }
    return base | kw


async def test_usage_groups_calls_and_counts_fallbacks(h):
    h.service.db.insert_llm_call(_row())
    h.service.db.insert_llm_call(_row(latency_ms=1200))
    h.service.db.insert_llm_call(
        _row(provider="groq", model="openai/gpt-oss-120b", fallback=True, cost_usd=0.0002, latency_ms=400)
    )
    h.service.db.insert_llm_call(_row(ok=False, error_kind="unavailable", tokens_in=0, tokens_out=0, cost_usd=0))
    r = await h.api.get("/api/llm/usage", params={"hours": 1})
    assert r.status_code == 200
    body = r.json()
    gemini = next(b for b in body["by"] if b["provider"] == "gemini")
    assert gemini["calls"] == 3 and gemini["ok_calls"] == 2 and gemini["tokens_in"] == 2000
    assert body["totals"]["calls"] == 4 and body["totals"]["fallback_calls"] == 1
    assert abs(body["totals"]["cost_usd"] - 0.0018) < 1e-9
    assert "prompt" not in str(body).replace("prompt_sha", "")  # no prompt text exists to leak


async def test_chat_cost_and_validation(h):
    h.service.db.insert_llm_call(_row(session_id="web-aaaa0001", cost_usd=0.01))
    h.service.db.insert_llm_call(_row(session_id="web-aaaa0001", cost_usd=0.02))
    r = await h.api.get("/api/chat/web-aaaa0001/cost")
    assert r.status_code == 200 and r.json()["calls"] == 2 and abs(r.json()["cost_usd"] - 0.03) < 1e-9
    assert (await h.api.get("/api/chat/bad id!/cost")).status_code == 422


async def test_product_detail_is_sanitized(h):
    clean = (await h.api.get("/api/products/merchant_a/A-101")).json()
    assert clean["price"] == 129.0 and clean["description"] and "tags" not in clean
    dirty = (await h.api.get("/api/products/merchant_b/B-106")).json()  # injection text in the description
    assert dirty.get("description_quarantined") is True and "description" not in dirty
    assert (await h.api.get("/api/products/merchant_x/A-101")).status_code == 404
    assert (await h.api.get("/api/products/merchant_a/NOPE")).status_code == 404


async def test_promo_detail_typed_fields(h):
    promo = (await h.api.get("/api/products/merchant_b/promo/BF-CASHBACK")).json()
    assert promo["cashback_percent"] == 20 and promo["excluded_categories"] == ["headphones"]
    assert "text" in promo or promo.get("text_quarantined") is True
    assert (await h.api.get("/api/products/merchant_a/promo/NOPE")).status_code == 404
