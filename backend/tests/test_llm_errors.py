"""B08: LLM errors never crash the server; the user gets a clear message."""

from __future__ import annotations

import pytest

from daraji_backend.agent.inspector import LLMInspector
from daraji_backend.agent.llm import LLM, LLMError, classify_instruction
from daraji_backend.agent.shopper import Shopper
from daraji_backend.orchestrator.service import InvalidVerdict


@pytest.fixture
def no_key(monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("HOME", "/nonexistent")  # no saved profile on disk either
    return LLM(api_key=None)


async def test_chat_without_key_raises_llm_error(no_key):
    with pytest.raises(LLMError, match="LLM_API_KEY"):
        await no_key.chat(system="s", messages=[{"role": "user", "content": "x"}], tools=[])


async def test_vision_without_key_raises_llm_error(no_key):
    with pytest.raises(LLMError, match="LLM_API_KEY"):
        await no_key.json_from_images(system="s", prompt="p", images=[(b"x", "image/png")], schema={})


async def test_classifier_without_key_raises_llm_error(no_key):
    with pytest.raises(LLMError):
        await classify_instruction(no_key, "ტექსტი")


async def test_inspector_without_key_becomes_invalid_verdict(no_key):
    with pytest.raises(InvalidVerdict):
        await LLMInspector(no_key).inspect(_order(), [(b"x", "image/png")])


async def test_shopper_without_key_answers_politely_and_keeps_history_clean(h, no_key):
    shopper = Shopper(h.service, no_key)
    out = await shopper.chat("s", "გამარჯობა")
    assert out.get("error") and "LLM_API_KEY" in out["reply"]
    assert shopper.session("s").messages == []  # history not corrupted


async def test_api_chat_without_key_returns_200_with_error(h, no_key):
    import httpx

    from daraji_backend.orchestrator.app import create_app

    app = create_app(h.service, Shopper(h.service, no_key), run_background=False)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.post("/api/chat", json={"session_id": "s", "message": "x"})
    assert r.status_code == 200 and r.json()["error"] is True


def _order():
    from datetime import date, datetime

    from daraji_backend.contracts import CheckoutClaims, CheckoutItem, Order, OrderState

    co = CheckoutClaims(
        checkout_id="C",
        merchant_id="merchant_a",
        reservation_id="R",
        total=1,
        delivery_by=date.today(),
        items=[CheckoutItem(product_id="A-101", name="x", category="headphones", unit_price=1)],
    )
    now = datetime.now()
    return Order(
        order_id="O",
        mandate_id="M",
        state=OrderState.INSPECTING,
        merchant_id="merchant_a",
        checkout_id="C",
        checkout_jwt="j",
        checkout=co,
        total=1,
        created_at=now,
        updated_at=now,
    )


async def test_missing_key_is_auth_kind_and_not_retryable(no_key):
    with pytest.raises(LLMError) as e:
        await no_key.chat(system="s", messages=[{"role": "user", "content": "x"}], tools=[])
    assert e.value.kind == "auth" and not e.value.retryable


def test_error_taxonomy_subclasses_keep_llm_error_and_message():
    from daraji_backend.agent.llm import LLMAuth, LLMInvalid, LLMRefused, LLMTruncated, LLMUnavailable

    for cls, kind in [
        (LLMUnavailable, "unavailable"),
        (LLMRefused, "refused"),
        (LLMTruncated, "truncated"),
        (LLMInvalid, "invalid"),
        (LLMAuth, "auth"),
    ]:
        exc = cls("ქართული ტექსტი")
        assert isinstance(exc, LLMError) and exc.kind == kind and str(exc) == "ქართული ტექსტი"
        assert exc.retryable is (kind == "unavailable")
    assert LLMError("x").kind == "invalid" and LLMError("x", kind="unavailable").retryable


async def test_anthropic_status_errors_map_to_kinds(monkeypatch):
    import anthropic
    import httpx

    def status(code):
        req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
        return anthropic.APIStatusError(f"e{code}", response=httpx.Response(code, request=req), body=None)

    for exc, kind in [
        (
            anthropic.RateLimitError(
                "rl", response=httpx.Response(429, request=httpx.Request("POST", "https://a")), body=None
            ),
            "unavailable",
        ),
        (status(529), "unavailable"),
        (status(401), "auth"),
        (status(400), "invalid"),
        (anthropic.APIConnectionError(request=httpx.Request("POST", "https://a")), "unavailable"),
    ]:
        assert LLM._map_error(exc).kind == kind
