"""AI-32: Gemini embedder (fake client, no key needed)."""

from types import SimpleNamespace as NS

import pytest

from daraji_backend.agent.llm import LLMAuth, LLMInvalid
from daraji_backend.config import Settings
from daraji_backend.retrieval.embed import GeminiEmbedder, make_embedder, normalize, vec_literal


def _client(calls, size=4):
    async def embed_content(*, model, contents, config):
        calls.append((model, list(contents), config))
        return NS(embeddings=[NS(values=[3.0, 4.0] + [0.0] * (size - 2)) for _ in contents])

    return NS(aio=NS(models=NS(embed_content=embed_content)))


async def test_embed_sets_task_type_dims_and_normalizes():
    calls = []
    e = GeminiEmbedder(model="gemini-embedding-001", api_key="k", dims=2)
    e._client = _client(calls)
    out = await e.embed(["ა", "ბ"], task="document")
    assert out == [[0.6, 0.8], [0.6, 0.8]]
    assert calls[0][2].task_type == "RETRIEVAL_DOCUMENT" and calls[0][2].output_dimensionality == 2
    await e.embed(["q"], task="query")
    assert calls[1][2].task_type == "RETRIEVAL_QUERY"


async def test_batches_of_100_and_empty_input():
    calls = []
    e = GeminiEmbedder(model="m", api_key="k", dims=2)
    e._client = _client(calls)
    assert len(await e.embed([str(i) for i in range(205)], "document")) == 205
    assert [len(c[1]) for c in calls] == [100, 100, 5]
    assert await e.embed([], "query") == []


async def test_wrong_size_is_invalid_and_missing_key_is_auth():
    e = GeminiEmbedder(model="m", api_key="k", dims=8)
    e._client = _client([], size=4)
    with pytest.raises(LLMInvalid):
        await e.embed(["x"], "query")
    with pytest.raises(LLMAuth):
        await GeminiEmbedder(model="m", api_key="", dims=8).embed(["x"], "query")


def test_make_embedder_needs_a_gemini_key():
    s = Settings(_env_file=None)
    assert s.SEARCH_MODE == "lexical"  # hybrid is opt-in
    assert make_embedder(s) is None  # no key
    s.LLM_API_KEY, s.LLM_PROVIDER = "k", "groq"
    assert make_embedder(s) is None  # not a Gemini key
    s.LLM_PROVIDER = "gemini"
    e = make_embedder(s)
    assert e is not None and e.model == "gemini-embedding-001" and e.dims == 768


def test_normalize_and_literal():
    assert abs(sum(x * x for x in normalize([3.0, 4.0])) - 1) < 1e-9
    assert normalize([0.0, 0.0]) == [0.0, 0.0]
    assert vec_literal([0.5, -1.0]) == "[0.500000,-1.000000]"
