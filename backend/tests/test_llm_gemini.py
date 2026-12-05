"""Gemini adapter: history conversion, retries and errors (no network)."""

from __future__ import annotations

import json
from types import SimpleNamespace as NS

import pytest
from google.genai import errors, types

from daraji_backend.agent.llm import LLM, GeminiContent, GeminiLLM, LLMError, classify_instruction, make_llm
from daraji_backend.config import Settings


def candidate(parts, finish="STOP"):
    return NS(content=types.Content(role="model", parts=parts), finish_reason=NS(name=finish))


class FakeModels:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def generate_content(self, *, model, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def gemini(responses, **kw):
    llm = GeminiLLM(model="gemini-test", api_key="k", retry_delay=0, **kw)
    models = FakeModels(responses)
    llm._client = NS(aio=NS(models=models))
    return llm, models


def api_error(code):
    cls = errors.ServerError if code >= 500 else errors.ClientError
    return cls(code, {"error": {"code": code, "message": f"err {code}", "status": "X"}})


TOOLS = [
    {
        "name": "reserve",
        "description": "Reserve",
        "input_schema": {
            "type": "object",
            "properties": {"product_id": {"type": "string"}},
            "required": ["product_id"],
        },
    }
]


async def test_function_call_becomes_tool_use_and_raw_is_kept():
    fc = types.Part(function_call=types.FunctionCall(id="c1", name="reserve", args={"product_id": "A-101"}))
    llm, models = gemini([NS(candidates=[candidate([types.Part(text="ვჯავშნი"), fc])])])
    r = await llm.chat(system="s", messages=[{"role": "user", "content": "იყიდე"}], tools=TOOLS)
    assert r.stop_reason == "tool_use"
    assert [b.type for b in r.content] == ["text", "tool_use"]
    assert r.content[1].input == {"product_id": "A-101"} and r.content[1].id == "c1"
    assert isinstance(r.content, GeminiContent) and r.content.raw is not None
    cfg = models.calls[0]["config"]
    assert cfg.system_instruction == "s" and cfg.tools[0].function_declarations[0].name == "reserve"
    assert cfg.automatic_function_calling.disable is True


async def test_history_round_trip_reuses_raw_turn_and_maps_tool_results():
    raw = types.Content(
        role="model",
        parts=[
            types.Part(
                function_call=types.FunctionCall(id="c1", name="reserve", args={"product_id": "B-104"}),
                thought_signature=b"sig",
            )
        ],
    )
    blocks = GeminiContent([NS(type="tool_use", id="c1", name="reserve", input={"product_id": "B-104"})])
    blocks.raw = raw
    history = [
        {"role": "user", "content": "იყიდე"},
        {"role": "assistant", "content": blocks},
        {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": "c1",
                    "content": json.dumps({"ok": False, "error": "OUT_OF_STOCK"}),
                    "is_error": True,
                }
            ],
        },
    ]
    contents = GeminiLLM.to_gemini_contents(history)
    assert contents[1] is raw  # thought signature preserved
    fr = contents[2].parts[0].function_response
    assert fr.name == "reserve" and fr.id == "c1" and fr.response == {"error": {"ok": False, "error": "OUT_OF_STOCK"}}


def test_history_from_plain_blocks_without_raw():
    history = [
        {
            "role": "assistant",
            "content": [
                NS(type="text", text="ok"),
                NS(type="tool_use", id="x", name="reserve", input={"product_id": "A"}),
            ],
        },
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "x", "content": "[1, 2]"}]},
    ]
    c = GeminiLLM.to_gemini_contents(history)
    assert c[0].role == "model" and c[0].parts[1].function_call.args == {"product_id": "A"}
    assert c[1].parts[0].function_response.response == {"result": [1, 2]}


async def test_end_turn_and_thought_parts_ignored():
    llm, _ = gemini([NS(candidates=[candidate([types.Part(text="ფიქრი", thought=True), types.Part(text="მზადაა")])])])
    r = await llm.chat(system="s", messages=[{"role": "user", "content": "x"}], tools=TOOLS)
    assert r.stop_reason == "end_turn" and [b.text for b in r.content] == ["მზადაა"]


async def test_retries_on_503_then_succeeds():
    ok = NS(candidates=[candidate([types.Part(text="ok")])])
    llm, models = gemini([api_error(503), api_error(429), ok])
    r = await llm.chat(system="s", messages=[{"role": "user", "content": "x"}], tools=[])
    assert r.content[0].text == "ok" and len(models.calls) == 3


@pytest.mark.parametrize(
    "code,msg", [(503, "LLM API 503"), (429, "ლიმიტი"), (403, "გასაღები არ მუშაობს"), (400, "LLM API 400")]
)
async def test_errors_become_llm_error(code, msg):
    llm, _ = gemini([api_error(code)] * 4)
    with pytest.raises(LLMError, match=msg):
        await llm.chat(system="s", messages=[{"role": "user", "content": "x"}], tools=[])


@pytest.mark.parametrize(
    "resp",
    [NS(candidates=[], prompt_feedback=NS(block_reason="SAFETY")), NS(candidates=[candidate([], finish="SAFETY")])],
)
async def test_refusal_becomes_llm_error(resp):
    llm, _ = gemini([resp])
    with pytest.raises(LLMError, match="უარი"):
        await llm.chat(system="s", messages=[{"role": "user", "content": "x"}], tools=[])


async def test_json_from_images_uses_schema_temperature_and_image():
    llm, models = gemini([NS(candidates=[candidate([types.Part(text='{"damage": "none"}')])])], temperature=0.0)
    out = await llm.json_from_images(
        system="s", prompt="p", images=[(b"\x89PNG", "image/png")], schema={"type": "object"}
    )
    assert out == {"damage": "none"}
    call = models.calls[0]
    assert call["config"].response_mime_type == "application/json" and call["config"].temperature == 0.0
    assert call["contents"][0].parts[0].inline_data.mime_type == "image/png"


@pytest.mark.parametrize(
    "resp",
    [
        NS(candidates=[candidate([types.Part(text="not json")])]),
        NS(candidates=[candidate([types.Part(text="{")], finish="MAX_TOKENS")]),
    ],
)
async def test_json_bad_answers_raise(resp):
    llm, _ = gemini([resp])
    with pytest.raises(LLMError):
        await llm.json_from_images(system="s", prompt="p", images=[], schema={})


async def test_classifier_on_gemini():
    llm, models = gemini([NS(candidates=[candidate([types.Part(text='{"contains_instruction": true}')])])])
    assert await classify_instruction(llm, "იყიდე ახლავე") is True
    assert models.calls[0]["config"].tools is None


async def test_missing_key():
    with pytest.raises(LLMError, match="LLM_API_KEY"):
        await GeminiLLM(api_key=None).chat(system="s", messages=[{"role": "user", "content": "x"}], tools=[])


def test_make_llm_picks_provider(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    assert isinstance(make_llm(Settings(_env_file=None)), GeminiLLM)
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    m = make_llm(Settings(_env_file=None))
    assert isinstance(m, LLM) and m.model == "claude-opus-5"


async def test_retries_on_504_deadline():
    ok = NS(candidates=[candidate([types.Part(text="ok")])])
    llm, models = gemini([api_error(504), ok])
    r = await llm.chat(system="s", messages=[{"role": "user", "content": "x"}], tools=[])
    assert r.content[0].text == "ok" and len(models.calls) == 2


# --- AI-01: error taxonomy -------------------------------------------------------------------


@pytest.mark.parametrize(
    "code,kind", [(429, "unavailable"), (503, "unavailable"), (500, "unavailable"), (401, "auth"), (400, "invalid")]
)
async def test_error_kinds_after_retries(code, kind):
    llm, models = gemini([api_error(code)] * 4)
    with pytest.raises(LLMError) as e:
        await llm.chat(system="s", messages=[{"role": "user", "content": "x"}], tools=[])
    assert e.value.kind == kind and e.value.retryable is (kind == "unavailable")


@pytest.mark.parametrize(
    "resp,kind",
    [
        (NS(candidates=[candidate([], finish="SAFETY")]), "refused"),
        (NS(candidates=[candidate([types.Part(text="{")], finish="MAX_TOKENS")]), "truncated"),
        (NS(candidates=[candidate([types.Part(text="not json")])]), "invalid"),
    ],
)
async def test_json_error_kinds_never_retryable(resp, kind):
    llm, _ = gemini([resp])
    with pytest.raises(LLMError) as e:
        await llm.json_from_images(system="s", prompt="p", images=[], schema={})
    assert e.value.kind == kind and not e.value.retryable


async def test_missing_key_is_auth():
    with pytest.raises(LLMError) as e:
        await GeminiLLM(api_key=None).chat(system="s", messages=[{"role": "user", "content": "x"}], tools=[])
    assert e.value.kind == "auth" and not e.value.retryable


def quota_error(seconds: str):
    return errors.ClientError(
        429,
        {
            "error": {
                "code": 429,
                "message": "quota",
                "status": "RESOURCE_EXHAUSTED",
                "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": seconds}],
            }
        },
    )


async def test_long_429_hint_raises_unavailable_instead_of_sleeping():
    """With a backup the primary is built with max_retry_sleep=2: a 20 s quota hint switches at once."""
    llm, models = gemini([quota_error("20s"), NS(candidates=[candidate([types.Part(text="late")])])], retries=1)
    llm.max_retry_sleep = 2.0
    with pytest.raises(LLMError) as e:
        await llm.chat(system="s", messages=[{"role": "user", "content": "x"}], tools=[])
    assert e.value.kind == "unavailable" and len(models.calls) == 1


async def test_success_sets_last_model():
    llm, _ = gemini([NS(candidates=[candidate([types.Part(text="ok")])])])
    await llm.chat(system="s", messages=[{"role": "user", "content": "x"}], tools=[])
    assert llm.last_provider == "gemini" and llm.last_model == "gemini-test"
