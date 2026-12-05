"""Text embeddings for retrieval (AI-32).

Exception to the "provider code stays in agent/llm.py" rule (agreed for the retrieval track): the embedding call
is Gemini-specific and lives here, so llm.py (the chat/vision adapter) stays untouched. It reuses llm.py's error
classes and outer timeout helper, so a failed embedding is an `LLMUnavailable` / `LLMAuth` / `LLMInvalid` like any
other LLM failure, and callers fall back to lexical search.

`gemini-embedding-001` returns 3072 dims; with `output_dimensionality` < 3072 the vector is truncated (MRL) and is
NOT unit length, so it is L2-normalized here. Query and document use different task types.
"""

from __future__ import annotations

import asyncio
import math
from typing import Any, Literal, Protocol

import httpx

from daraji_backend.agent.llm import (
    LIMIT_KA,
    NO_KEY_KA,
    REQUEST_TIMEOUT_MS,
    LLMAuth,
    LLMInvalid,
    LLMUnavailable,
    _bounded,
    net_errors,
)
from daraji_backend.config import Settings, settings

Task = Literal["query", "document"]
TASK_TYPES = {"query": "RETRIEVAL_QUERY", "document": "RETRIEVAL_DOCUMENT"}
BATCH = 100  # Gemini embed_content batch limit
TABLE_DIMS = 768  # product_index / kb_chunk column type: halfvec(768)


class Embedder(Protocol):
    model: str
    dims: int

    async def embed(self, texts: list[str], task: Task) -> list[list[float]]: ...


def normalize(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v] if n else list(v)


class GeminiEmbedder:
    def __init__(self, model: str, api_key: str, dims: int = TABLE_DIMS, timeout: float | None = 3.0):
        self.model, self.dims, self.timeout = model, dims, timeout
        self._api_key = api_key
        self._client: Any = None

    @property
    def client(self) -> Any:
        if self._client is None:
            if not self._api_key:
                raise LLMAuth(NO_KEY_KA)
            from google import genai
            from google.genai import types

            self._client = genai.Client(
                api_key=self._api_key, http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS)
            )
        return self._client

    async def embed(self, texts: list[str], task: Task) -> list[list[float]]:
        if not texts:
            return []
        return await _bounded(self._embed(texts, task), self.timeout)

    async def _embed(self, texts: list[str], task: Task) -> list[list[float]]:
        from google.genai import errors, types

        client = self.client
        cfg = types.EmbedContentConfig(task_type=TASK_TYPES[task], output_dimensionality=self.dims)

        async def one(batch: list[str]) -> list[list[float]]:
            try:
                res = await client.aio.models.embed_content(model=self.model, contents=batch, config=cfg)
            except errors.APIError as exc:
                if exc.code in (401, 403):
                    raise LLMAuth(NO_KEY_KA) from exc
                if exc.code == 429 or (exc.code or 0) >= 500:
                    raise LLMUnavailable(LIMIT_KA) from exc
                raise LLMInvalid(f"embedding: {exc.code}") from exc
            except (*net_errors(), httpx.HTTPError) as exc:  # connection / read errors (httpx2 too): an outage
                raise LLMUnavailable(f"embedding: {type(exc).__name__}") from exc
            vecs = [list(e.values or [])[: self.dims] for e in (res.embeddings or [])]
            if len(vecs) != len(batch) or any(len(v) != self.dims for v in vecs):
                raise LLMInvalid("embedding: wrong count or size")
            return [normalize(v) for v in vecs]

        # batches run concurrently: the whole call shares one timeout, so serial batches would time out a
        # large index build (3 batches x ~1 s > SEARCH_EMBED_TIMEOUT_S) and silently drop it to trigram
        batches = [texts[i : i + BATCH] for i in range(0, len(texts), BATCH)]
        if len(batches) == 1:
            return await one(batches[0])
        tasks = [asyncio.ensure_future(one(b)) for b in batches]
        try:
            results = await asyncio.gather(*tasks)
        except BaseException:
            for t in tasks:  # one batch failed or the timeout hit: stop the others
                t.cancel()
            raise
        return [v for r in results for v in r]


def make_embedder(s: Settings = settings) -> GeminiEmbedder | None:
    """None when there is no Gemini key: the key in LLM_API_KEY is a Gemini key only for LLM_PROVIDER=gemini."""
    if s.LLM_PROVIDER != "gemini" or not s.LLM_API_KEY:
        return None
    return GeminiEmbedder(s.EMBEDDING_MODEL, s.LLM_API_KEY, dims=s.EMBEDDING_DIMS, timeout=s.SEARCH_EMBED_TIMEOUT_S)


def vec_literal(v: list[float]) -> str:
    """pgvector text form, bound as a parameter and cast to extensions.halfvec."""
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"
