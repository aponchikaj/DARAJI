"""Review regressions for the LLM provider layer (llm.py, embed.py). No network."""

from __future__ import annotations

import asyncio
import json
import time
from types import SimpleNamespace as NS

import httpx2
import pytest
from google.genai import types

from daraji_backend.agent.llm import (
    LLM,
    FallbackLLM,
    GeminiContent,
    GeminiLLM,
    GroqContent,
    GroqLLM,
    LLMAuth,
    LLMInvalid,
    LLMUnavailable,
    _parse_json,
    make_llm,
)
from daraji_backend.config import Settings
from daraji_backend.retrieval.embed import GeminiEmbedder

# --- helpers ------------------------------------------------------------------------------------


class FakeGeminiModels:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    async def generate_content(self, *, model, contents, config):
        self.calls += 1
        r = self.outcomes.pop(0)
        if isinstance(r, BaseException):
            raise r
        return r


def gemini(outcomes, **kw):
    llm = GeminiLLM(model="gemini-test", api_key="k", retry_delay=0, **kw)
    models = FakeGeminiModels(outcomes)
    llm._client = NS(aio=NS(models=models))
    return llm, models


def gemini_text(text="ok"):
    cand = NS(content=types.Content(role="model", parts=[types.Part(text=text)]), finish_reason=NS(name="STOP"))
    return NS(candidates=[cand], usage_metadata=None)


def connect_error():
    return httpx2.ConnectError("connection refused")


class FakeBackup:
    provider, model, last_model = "groq", "openai/gpt-oss-120b", ""

    def __init__(self):
        self.calls = 0

    async def chat(self, **kw):
        self.calls += 1
        self.last_model = self.model
        blocks = GroqContent([NS(type="text", text="backup")])
        return NS(content=blocks, stop_reason="end_turn")


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


USER = [{"role": "user", "content": "x"}]

# --- Gemini: httpx2 transport errors are an outage ----------------------------------------------


async def test_gemini_connect_error_is_unavailable():
    """google-genai uses httpx2 and does not wrap its errors; they are not OSError."""
    llm, _ = gemini([connect_error()], retries=0)
    with pytest.raises(LLMUnavailable):
        await llm.chat(system="s", messages=USER, tools=[])


async def test_gemini_connect_error_is_retried():
    llm, models = gemini([connect_error(), gemini_text("ok")], retries=1)
    r = await llm.chat(system="s", messages=USER, tools=[])
    assert r.content[0].text == "ok" and models.calls == 2


async def test_gemini_connect_error_falls_back_to_backup():
    primary, _ = gemini([connect_error()], retries=0)
    backup = FakeBackup()
    llm = FallbackLLM(primary, backup, failures=3)
    r = await llm.chat(system="s", messages=USER, tools=[])
    assert r.content[0].text == "backup" and backup.calls == 1 and llm.fallbacks == 1


# --- FallbackLLM: a cancelled probe must not pin every call to the backup -----------------------


class CancellingPrimary:
    provider, model, last_model = "gemini", "gemini-x", ""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    async def chat(self, **kw):
        self.calls += 1
        r = self.outcomes.pop(0)
        if isinstance(r, BaseException):
            raise r
        self.last_model = self.model
        return NS(content=GeminiContent([NS(type="text", text=r)]), stop_reason="end_turn")


async def test_cancelled_half_open_probe_frees_the_probe_slot():
    clock = Clock()
    primary = CancellingPrimary([LLMUnavailable("429"), asyncio.CancelledError(), "primary-back"])
    backup = FakeBackup()
    llm = FallbackLLM(primary, backup, failures=1, cooldown=10, clock=clock)
    await llm.chat(system="s", messages=USER, tools=[])  # outage -> breaker opens
    assert llm.breaker_open
    clock.t += 11  # cooldown over: next call is the probe
    with pytest.raises(asyncio.CancelledError):
        await llm.chat(system="s", messages=USER, tools=[])
    r = await llm.chat(system="s", messages=USER, tools=[])  # must probe the primary again
    assert r.content[0].text == "primary-back" and primary.calls == 3
    assert not llm.breaker_open and llm.last_provider == "gemini"


async def test_unmapped_error_in_probe_frees_the_probe_slot():
    clock = Clock()
    primary = CancellingPrimary([LLMUnavailable("429"), AttributeError("sdk bug"), "primary-back"])
    llm = FallbackLLM(primary, FakeBackup(), failures=1, cooldown=10, clock=clock)
    await llm.chat(system="s", messages=USER, tools=[])
    clock.t += 11
    with pytest.raises(AttributeError):
        await llm.chat(system="s", messages=USER, tools=[])
    r = await llm.chat(system="s", messages=USER, tools=[])
    assert r.content[0].text == "primary-back"


# --- Anthropic primary after a Groq-answered turn -----------------------------------------------


class FakeAnthropicMessages:
    def __init__(self, outcome=None):
        self.kw = None
        self.outcome = outcome

    async def create(self, **kw):
        if self.outcome is not None:
            raise self.outcome
        json.dumps(kw["messages"])  # what the SDK does: SimpleNamespace blocks fail here with TypeError
        self.kw = kw
        usage = NS(input_tokens=1, output_tokens=1, cache_read_input_tokens=0, cache_creation_input_tokens=0)
        return NS(content=[NS(type="text", text="ok")], stop_reason="end_turn", usage=usage)


def claude(outcome=None):
    llm = LLM(model="claude-opus-5", api_key="k", timeout=5)
    fake = FakeAnthropicMessages(outcome)
    llm._client = NS(messages=fake)
    return llm, fake


async def test_anthropic_accepts_history_produced_by_groq():
    llm, fake = claude()
    groq_turn = GroqContent([NS(type="text", text="ვეძებ"), NS(type="tool_use", id="c1", name="t", input={"a": 1})])
    blank = GroqContent()  # a blank backup answer kept in history
    history = [
        {"role": "user", "content": "x"},
        {"role": "assistant", "content": groq_turn},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "c1", "content": "{}"}]},
        {"role": "assistant", "content": blank},
        {"role": "user", "content": "next"},
    ]
    await llm.chat(system="s", messages=history, tools=[])
    sent = fake.kw["messages"]
    assert sent[1]["content"] == [
        {"type": "text", "text": "ვეძებ"},
        {"type": "tool_use", "id": "c1", "name": "t", "input": {"a": 1}},
    ]
    assert all(m["content"] for m in sent)  # the empty assistant turn is dropped
    assert history[1]["content"] is groq_turn  # caller's history untouched


async def test_anthropic_type_error_is_not_reported_as_missing_key():
    llm, _ = claude(TypeError("Object of type X is not JSON serializable"))
    with pytest.raises(LLMInvalid):
        await llm.chat(system="s", messages=USER, tools=[])
    llm, _ = claude(TypeError('"Could not resolve authentication method. Expected one of api_key"'))
    with pytest.raises(LLMAuth):
        await llm.chat(system="s", messages=USER, tools=[])


def test_anthropic_primary_with_backup_does_not_sdk_retry():
    s = Settings(_env_file=None, LLM_PROVIDER="anthropic", LLM_API_KEY="k", LLM_FALLBACK_PROVIDER="groq")
    s.GROQ_API_KEY = "g"
    llm = make_llm(s)
    assert isinstance(llm, FallbackLLM)
    assert llm.primary.client.max_retries == 0
    alone = make_llm(Settings(_env_file=None, LLM_PROVIDER="anthropic", LLM_API_KEY="k"))
    assert isinstance(alone, LLM) and alone.client.max_retries == 2  # SDK default kept


# --- empty turns in history conversion ----------------------------------------------------------


def test_blank_backup_turn_is_not_sent_as_empty_content():
    history = [
        {"role": "user", "content": "x"},
        {"role": "assistant", "content": GroqContent()},
        {"role": "user", "content": "again"},
    ]
    contents = GeminiLLM.to_gemini_contents(history)
    assert all(c.parts for c in contents) and [c.role for c in contents] == ["user", "user"]
    gem = GeminiContent()  # Gemini answered with thoughts only: raw has no parts
    gem.raw = types.Content(role="model", parts=None)
    contents = GeminiLLM.to_gemini_contents([history[0], {"role": "assistant", "content": gem}, history[2]])
    assert all(c.parts for c in contents)
    msgs = GroqLLM.to_openai_messages("sys", history)
    assert [m["role"] for m in msgs] == ["system", "user", "user"]


async def test_gemini_json_without_content_is_invalid_not_attribute_error():
    cand = NS(content=None, finish_reason=NS(name="STOP"))
    llm, _ = gemini([NS(candidates=[cand], usage_metadata=None)])
    with pytest.raises(LLMInvalid):
        await llm.json_from_images(system="s", prompt="p", images=[], schema={})


def test_json_answer_must_be_an_object():
    with pytest.raises(LLMInvalid):
        _parse_json("[1, 2]")
    assert _parse_json('{"a": 1}') == {"a": 1}


# --- embedder -----------------------------------------------------------------------------------


async def test_embed_connect_error_is_unavailable():
    async def embed_content(**kw):
        raise connect_error()

    e = GeminiEmbedder(model="m", api_key="k", dims=2)
    e._client = NS(aio=NS(models=NS(embed_content=embed_content)))
    with pytest.raises(LLMUnavailable):
        await e.embed(["x"], "query")


async def test_embed_batches_run_concurrently_inside_one_timeout():
    async def embed_content(*, model, contents, config):
        await asyncio.sleep(0.2)
        return NS(embeddings=[NS(values=[float(i + 1), 0.0]) for i, _ in enumerate(contents)])

    e = GeminiEmbedder(model="m", api_key="k", dims=2, timeout=0.5)  # 3 serial batches = 0.6 s
    e._client = NS(aio=NS(models=NS(embed_content=embed_content)))
    t = time.perf_counter()
    out = await e.embed([str(i) for i in range(250)], "document")
    assert len(out) == 250 and out[0] == [1.0, 0.0]
    assert time.perf_counter() - t < 0.45
