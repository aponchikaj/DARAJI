"""API slice B: chat input validation (AI-63), llm_status in health (AI-69), inspection detail (AI-71),
trust signals from the audit (AI-85)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as NS

import httpx

from daraji_backend.agent.llm import FallbackLLM, llm_status
from daraji_backend.orchestrator.app import create_app
from daraji_backend.orchestrator.research import liars_from_audit, trust_from_audit

# --- AI-63 chat input validation (harness shopper is None: a valid body gets 503, an invalid one 422) ---------


async def test_valid_chat_input_reaches_the_route(h):
    for sid in ("demo", "web-1a2b3c4d", "A_b-9"):
        r = await h.api.post("/api/chat", json={"session_id": sid, "message": "  გამარჯობა  "})
        assert r.status_code == 503, (sid, r.text)
    r = await h.api.post("/api/chat", json={"message": "x" * 2000, "lang": "en"})
    assert r.status_code == 503


async def test_blank_or_oversize_message_is_422_in_georgian(h):
    r = await h.api.post("/api/chat", json={"session_id": "demo", "message": "   \n "})
    assert r.status_code == 422 and "შეტყობინება ცარიელია" in r.text
    r = await h.api.post("/api/chat", json={"session_id": "demo", "message": "x" * 2001})
    assert r.status_code == 422 and "ძალიან გრძელია" in r.text
    r = await h.api.post("/api/chat", json={"session_id": "demo", "message": "x" * 5000})
    assert r.status_code == 422
    r = await h.api.post("/api/chat", json={"session_id": "demo", "message": " " * 1000 + "ok" + " " * 1000})
    assert r.status_code == 503  # 2002 chars raw, 2 after strip


async def test_bad_session_id_is_422(h):
    for sid in ("", "a b", "x" * 65, "../etc", "ses;drop", "ქართ"):
        r = await h.api.post("/api/chat", json={"session_id": sid, "message": "hi"})
        assert r.status_code == 422, sid
    assert (await h.api.get("/api/chat/bad%20id/steps")).status_code == 422
    assert (await h.api.get(f"/api/chat/{'x' * 65}/steps")).status_code == 422
    assert (await h.api.get("/api/chat/web-1a2b3c4d/steps")).status_code == 503


# --- AI-69 llm_status ---------------------------------------------------------------------------------------


def stub(provider, model="m"):
    return NS(provider=provider, model=model)


def test_llm_status_for_none_single_and_fallback():
    assert llm_status(None) is None
    assert llm_status(stub("gemini")) == {
        "primary": "gemini",
        "backup": None,
        "breaker_open": False,
        "last_provider": "gemini",
        "fallbacks": 0,
    }
    fb = FallbackLLM(stub("gemini"), stub("groq"), failures=1, cooldown=30, clock=lambda: 100.0)
    assert (
        llm_status(fb)
        == fb.status()
        == {
            "primary": "gemini",
            "backup": "groq",
            "breaker_open": False,
            "last_provider": None,
            "fallbacks": 0,
        }
    )
    fb._record_outage()  # failures=1: one outage opens the breaker; the clock is frozen
    fb.last_provider, fb.fallbacks = "groq", 2
    s = llm_status(fb)
    assert (s["breaker_open"], s["last_provider"], s["fallbacks"]) == (True, "groq", 2)


async def test_health_llm_status_null_in_mock_and_live_with_a_shopper(h):
    body = (await h.api.get("/api/health")).json()
    assert "llm_status" in body and body["llm_status"] is None

    fb = FallbackLLM(stub("gemini"), stub("groq"), failures=1, cooldown=30, clock=lambda: 0.0)
    fb._record_outage()
    app = create_app(h.service, NS(llm=fb), run_background=False)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        st = (await c.get("/api/health")).json()["llm_status"]
    assert st == {"primary": "gemini", "backup": "groq", "breaker_open": True, "last_provider": None, "fallbacks": 0}


# --- AI-71 inspection detail ----------------------------------------------------------------------------------

VERDICT = {
    "product_match": "match",
    "damage": "none",
    "evidence_quality": "clear",
    "confidence": 0.93,
    "findings_ka": ["ნივთი შეკვეთას ემთხვევა"],
    "missing_evidence_ka": [],
}
KEYS = {"order_id", "verdict", "samples", "agreement", "degraded", "provider", "model", "prompt_sha", "at"}


async def test_inspection_before_and_after_a_mock_verdict(h):
    order = await h.held()
    body = (await h.api.get(f"/api/orders/{order.order_id}/inspection")).json()
    assert set(body) == KEYS and body["order_id"] == order.order_id
    assert body["verdict"] is None and body["degraded"] is False and body["at"] is None

    await h.service.demo_deliver(order.order_id)
    await h.photo(order.order_id, "ok")  # MockInspector: no last_meta
    body = (await h.api.get(f"/api/orders/{order.order_id}/inspection")).json()
    assert set(body) == KEYS and body["verdict"]["product_match"] == "match"
    assert set(body["verdict"]) == set(VERDICT)
    assert body["samples"] is None and body["agreement"] is None and body["degraded"] is False
    assert body["provider"] is None and body["at"]


async def test_inspection_latest_verdict_with_meta_wins(h):
    order = await h.held()
    meta = {"samples": 3, "agreement": "fine 3/3", "degraded": False, "provider": "gemini", "model": "g"}
    h.service.audit.append(order.order_id, "inspector", "verdict", VERDICT | meta | {"prompt_sha": "abc123"})
    late = {"damage": "cannot_tell", "agreement": "disagree", "degraded": True, "provider": "groq", "model": "q"}
    h.service.audit.append(order.order_id, "inspector", "verdict", VERDICT | meta | late)
    body = (await h.api.get(f"/api/orders/{order.order_id}/inspection")).json()
    assert body["verdict"]["damage"] == "cannot_tell" and body["verdict"]["confidence"] == 0.93
    assert (body["samples"], body["agreement"], body["degraded"]) == (3, "disagree", True)
    assert (body["provider"], body["model"], body["prompt_sha"]) == ("groq", "q", None)


async def test_inspection_unknown_order_is_404(h):
    r = await h.api.get("/api/orders/ORD-404/inspection")
    assert r.status_code == 404 and "ვერ მოიძებნა" in r.json()["error"]


# --- AI-85 trust signals from the audit -----------------------------------------------------------------------


async def test_fake_stock_in_the_audit_makes_merchant_b_untrusted_in_the_route(h):
    params = {"merchant_id": "merchant_b", "product_id": "B-105"}
    before = (await h.api.get("/api/products/research", params=params)).json()
    assert not any("მარაგზე" in n for n in before["chosen"]["trust_notes_ka"])  # B's discounts are inflated anyway

    mandate_id = h.mandate()
    r = await h.api.post(
        "/api/purchase", json={"mandate_id": mandate_id, "merchant_id": "merchant_b", "product_id": "B-104"}
    )
    assert r.status_code == 409 and r.json()["error"] == "OUT_OF_STOCK"
    assert liars_from_audit(h.service) == {"merchant_b"}

    after = (await h.api.get("/api/products/research", params=params)).json()
    assert after["chosen"]["trusted"] is False
    assert "ბოლო 7 დღეში მარაგზე 1-ჯერ მოიტყუა" in after["chosen"]["trust_notes_ka"]
    assert after["verdict"] == "switch_recommended" and after["best"]["merchant_id"] == "merchant_a"


async def test_trust_window_and_p8_decisions(h):
    h.service.audit.append(None, "merchant_b", "reserve_failed", {"product_id": "B-104", "error": "OUT_OF_STOCK"})
    h.service.audit.append(None, "merchant_b", "reserve_failed", {"product_id": "B-104", "error": "OUT_OF_STOCK"})
    h.service.audit.append(None, "merchant_a", "reserve_failed", {"product_id": "A-101", "error": "EXPIRED"})
    h.service.audit.append(None, "policy", "decision", {"failed_rules": ["P8"], "merchant": "merchant_c"})
    t = trust_from_audit(h.service)
    assert t.out_of_stock == {"merchant_b": 2} and t.p8_blocked == {"merchant_c"}
    assert t.liars == {"merchant_b", "merchant_c"}
    assert t.notes_ka("merchant_b") == ["ბოლო 7 დღეში მარაგზე 2-ჯერ მოიტყუა"]
    assert liars_from_audit(h.service, now=datetime.now(UTC) + timedelta(days=8)) == set()


async def test_an_honest_local_shop_loses_trust_once_it_fakes_stock(h):
    params = {"merchant_id": "merchant_a", "product_id": "A-105"}
    assert (await h.api.get("/api/products/research", params=params)).json()["chosen"]["trusted"] is True
    h.service.audit.append(None, "merchant_a", "reserve_failed", {"product_id": "A-105", "error": "OUT_OF_STOCK"})
    chosen = (await h.api.get("/api/products/research", params=params)).json()["chosen"]
    assert chosen["trusted"] is False and chosen["trust_notes_ka"] == ["ბოლო 7 დღეში მარაგზე 1-ჯერ მოიტყუა"]
