"""AI-49 / AI-54: llm_calls usage rows, cost estimate, sink isolation, per-order cost API, session budget."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

from daraji_backend.agent import usage
from daraji_backend.agent.llm import LLM, FallbackLLM, GeminiLLM, GroqLLM, LLMRefused, LLMUnavailable
from daraji_backend.orchestrator.db import DB

PROMPT = "SECRET PROMPT TEXT ქართული"
SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}


@pytest.fixture
def rows():
    got: list[dict] = []
    usage.set_usage_sink(got.append)
    usage.reset_session_costs()
    yield got
    usage.set_usage_sink(None)
    usage.reset_session_costs()


def _no_prompt(row: dict) -> None:
    assert all(PROMPT not in str(v) for v in row.values())


# --- cost -------------------------------------------------------------------------


def test_cost_known_model():
    # 1M fresh input at $0.30 + 1M output at $2.50 (gemini-3.5-flash-lite estimate)
    assert usage.cost_usd("gemini-3.5-flash-lite", 1_000_000, 1_000_000) == pytest.approx(2.80)
    # cached tokens use the cached price
    assert usage.cost_usd("gemini-3.5-flash-lite", 1_000_000, 0, tokens_cached=1_000_000) == pytest.approx(0.03)
    assert usage.cost_usd("models/gemini-3.5-flash-lite", 1000, 0) == pytest.approx(0.0003)


def test_cost_unknown_model_is_none():
    assert usage.cost_usd("some/unknown-model", 1000, 1000) is None
    assert usage.cost_usd("claude-opus-5", None, None) is None


# --- context and meter ------------------------------------------------------------


def test_context_nests_and_meter_emits(rows):
    with usage.llm_context(session_id="s1", purpose="shopper"):
        with usage.llm_context(order_id="ORD-1", prompt_sha="abc123"):
            with usage.meter("gemini", "gemini-3.5-flash-lite", "chat") as m:
                m.record(tokens_in=100, tokens_out=10, finish_reason="STOP")
    (r,) = rows
    assert r["session_id"] == "s1" and r["order_id"] == "ORD-1" and r["purpose"] == "shopper"
    assert r["prompt_sha"] == "abc123" and r["ok"] is True and r["error_kind"] is None and r["fallback"] is False
    assert r["cost_usd"] == pytest.approx((100 * 0.30 + 10 * 2.50) / 1e6)
    assert r["latency_ms"] >= 0
    with usage.meter("gemini", "m", "json", images=2):
        pass
    with usage.meter("gemini", "m", "json"):
        pass
    assert [r["purpose"] for r in rows[1:]] == ["inspector", "classifier"]  # derived without a context
    assert rows[1]["session_id"] is None


def test_meter_records_error_kind(rows):
    with pytest.raises(LLMRefused):
        with usage.meter("groq", "openai/gpt-oss-20b", "json"):
            raise LLMRefused("no")
    with pytest.raises(ValueError):
        with usage.meter("groq", "openai/gpt-oss-20b", "json"):
            raise ValueError("x")
    assert [(r["ok"], r["error_kind"]) for r in rows] == [(False, "refused"), (False, "ValueError")]


def test_broken_sink_never_breaks_a_call():
    def boom(_row):
        raise RuntimeError("db down")

    usage.set_usage_sink(boom)
    try:
        with usage.meter("gemini", "m", "chat"):
            pass  # no exception escapes
    finally:
        usage.set_usage_sink(None)


def test_budget(rows):
    assert not usage.budget_exceeded("s9", 0.01)
    with usage.llm_context(session_id="s9"):
        with usage.meter("anthropic", "claude-opus-5", "chat") as m:
            m.record(tokens_in=1000, tokens_out=1000)  # 0.005 + 0.025
    assert usage.session_cost("s9") == pytest.approx(0.03)
    assert usage.budget_exceeded("s9", 0.01)
    assert not usage.budget_exceeded("s9", 0)  # 0 = off
    assert not usage.budget_exceeded("other", 0.01)


# --- providers read their own SDK usage -------------------------------------------


async def test_gemini_usage_fields(rows):
    from google.genai import types

    resp = types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                content=types.Content(role="model", parts=[types.Part(text='{"ok": true}')]), finish_reason="STOP"
            )
        ],
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=1200, candidates_token_count=40, thoughts_token_count=60, cached_content_token_count=200
        ),
    )
    llm = GeminiLLM(model="gemini-3.5-flash-lite", api_key="k")

    async def fake_generate(contents, config):
        return resp

    llm._generate = fake_generate
    assert await llm.json_from_images(system="s", prompt=PROMPT, images=[(b"x", "image/jpeg")], schema=SCHEMA) == {
        "ok": True
    }
    (r,) = rows
    assert (r["provider"], r["kind"], r["purpose"]) == ("gemini", "json", "inspector")
    assert (r["tokens_in"], r["tokens_out"], r["tokens_cached"], r["tokens_thought"]) == (1200, 100, 200, 60)
    assert r["finish_reason"] == "STOP"
    assert r["cost_usd"] == pytest.approx((1000 * 0.30 + 200 * 0.03 + 100 * 2.50) / 1e6)
    _no_prompt(r)


async def test_groq_usage_fields(rows):
    resp = NS(
        choices=[NS(finish_reason="stop", message=NS(content="hi", tool_calls=None))],
        usage=NS(
            prompt_tokens=500,
            completion_tokens=80,
            prompt_tokens_details=NS(cached_tokens=100),
            completion_tokens_details=NS(reasoning_tokens=30),
        ),
    )
    llm = GroqLLM(model="openai/gpt-oss-120b", api_key="k")

    async def fake_create(**kw):
        return resp

    llm._create = fake_create
    with usage.llm_context(session_id="sess"):
        await llm.chat(system="s", messages=[{"role": "user", "content": PROMPT}], tools=[])
    (r,) = rows
    assert (r["provider"], r["model"], r["kind"], r["purpose"], r["session_id"]) == (
        "groq",
        "openai/gpt-oss-120b",
        "chat",
        "shopper",
        "sess",
    )
    assert (r["tokens_in"], r["tokens_out"], r["tokens_cached"], r["tokens_thought"]) == (500, 80, 100, 30)
    assert r["finish_reason"] == "stop"
    _no_prompt(r)


async def test_anthropic_usage_fields_and_refusal(rows):
    def message(stop):
        return NS(
            stop_reason=stop,
            content=[NS(type="text", text="ok")],
            usage=NS(
                input_tokens=100,
                output_tokens=20,
                cache_read_input_tokens=300,
                cache_creation_input_tokens=50,
                output_tokens_details=None,
            ),
        )

    llm = LLM(model="claude-opus-5", api_key="k")
    replies = [message("end_turn"), message("refusal")]

    async def fake_create(**kw):
        return replies.pop(0)

    llm._create = fake_create
    await llm.chat(system="s", messages=[{"role": "user", "content": PROMPT}], tools=[])
    with pytest.raises(LLMRefused):
        await llm.chat(system="s", messages=[{"role": "user", "content": PROMPT}], tools=[])
    ok, refused = rows
    assert (ok["tokens_in"], ok["tokens_cached"], ok["tokens_out"]) == (450, 300, 20)
    assert ok["cost_usd"] == pytest.approx((100 * 5 + 300 * 0.5 + 50 * 6.25 + 20 * 25) / 1e6)
    assert (refused["ok"], refused["error_kind"], refused["tokens_in"]) == (False, "refused", 450)


async def test_fallback_rows(rows):
    class Down:
        provider, model, last_model = "gemini", "gemini-3.5-flash-lite", ""

        async def chat(self, **kw):
            with usage.meter(self.provider, self.model, "chat"):
                raise LLMUnavailable("down")

    class Up:
        provider, model, last_model = "groq", "openai/gpt-oss-120b", ""

        async def chat(self, **kw):
            with usage.meter(self.provider, self.model, "chat") as m:
                m.record(tokens_in=10, tokens_out=5)
            return NS(content=[], stop_reason="end_turn")

    llm = FallbackLLM(Down(), Up())
    await llm.chat(system="s", messages=[{"role": "user", "content": PROMPT}], tools=[])
    assert [(r["provider"], r["ok"], r["error_kind"], r["fallback"]) for r in rows] == [
        ("gemini", False, "unavailable", False),
        ("groq", True, None, True),
    ]
    rows.clear()
    injected = FallbackLLM(Down(), Up(), fault="429")
    await injected.chat(system="s", messages=[{"role": "user", "content": "x"}], tools=[])
    assert rows[0]["finish_reason"] == "fault_inject_429" and rows[0]["ok"] is False
    assert rows[1]["fallback"] is True


# --- Postgres sink and the cost API -----------------------------------------------


def _row(**kw):
    base = {
        "provider": "gemini",
        "model": "gemini-3.5-flash-lite",
        "kind": "json",
        "purpose": "inspector",
        "session_id": None,
        "order_id": "ORD-1",
        "tokens_in": 1000,
        "tokens_out": 100,
        "tokens_cached": None,
        "tokens_thought": None,
        "latency_ms": 900,
        "finish_reason": "STOP",
        "ok": True,
        "error_kind": None,
        "fallback": False,
        "prompt_sha": None,
        "cost_usd": 0.00055,
    }
    return {**base, **kw}


def test_db_sink_roundtrip(pg_schema):
    db = DB(*pg_schema)
    db.insert_llm_call(_row())
    db.insert_llm_call(_row(tokens_in=None, tokens_out=None, cost_usd=None, ok=False, error_kind="unavailable"))
    db.insert_llm_call(_row(order_id=None, session_id="s1", kind="chat", purpose="shopper", cost_usd=0.002))
    db.insert_llm_call(_row(kind="nonsense"))  # CHECK violation: logged and dropped, no exception
    assert db.llm_cost("ORD-1") == {"calls": 2, "tokens_in": 1000, "tokens_out": 100, "cost_usd": 0.00055}
    assert db.session_cost("s1") == pytest.approx(0.002)
    cols = {
        r[0]
        for r in db.conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_schema=%s AND table_name='llm_calls'",
            (db.schema,),
        )
    }
    assert not {"prompt", "prompt_text", "content", "messages", "images"} & cols
    db.close()
    db.insert_llm_call(_row())  # closed DB: silently ignored, does not reconnect


async def test_cost_endpoint(h):
    order = await h.held()
    h.service.db.insert_llm_call(_row(order_id=order.order_id, tokens_in=10, tokens_out=5, cost_usd=0.25))
    h.service.db.insert_llm_call(_row(order_id=order.order_id, tokens_in=20, tokens_out=5, cost_usd=0.5))
    r = await h.api.get(f"/api/orders/{order.order_id}/cost")
    assert r.status_code == 200
    assert r.json() == {"order_id": order.order_id, "calls": 2, "tokens_in": 30, "tokens_out": 10, "cost_usd": 0.75}
    assert (await h.api.get("/api/orders/ORD-404/cost")).status_code == 404


def test_build_service_wires_the_db_sink(h):
    assert usage._sink == h.service.db.insert_llm_call
