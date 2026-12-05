"""Deterministic offline embedder: character trigrams of the casefolded text hashed into 768 buckets."""

from __future__ import annotations

import hashlib
import unicodedata

from daraji_backend.agent.llm import LLMUnavailable
from daraji_backend.retrieval.embed import normalize


def _vec(text: str, dims: int) -> list[float]:
    v = [0.0] * dims
    for word in unicodedata.normalize("NFKC", text).casefold().split():
        w = f" {word} "
        for i in range(len(w) - 2):
            h = int.from_bytes(hashlib.md5(w[i : i + 3].encode()).digest()[:4], "little")
            v[h % dims] += 1.0
    return normalize(v)


class FakeEmbedder:
    model = "fake-trigram-768"
    dims = 768

    def __init__(self):
        self.calls: list[tuple[str, int]] = []

    async def embed(self, texts: list[str], task: str) -> list[list[float]]:
        self.calls.append((task, len(texts)))
        return [_vec(t, self.dims) for t in texts]


class DownEmbedder:
    model = "down"
    dims = 768

    async def embed(self, texts: list[str], task: str) -> list[list[float]]:
        raise LLMUnavailable("down")
