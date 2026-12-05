"""Hybrid product retrieval (AI-34): trigram + vector + the merchants' lexical ranking, fused by RRF.

Off by default (SEARCH_MODE=lexical). Retrieval only proposes candidate (merchant_id, product_id) keys; live price
and stock still come from the merchant MCP, and Policy runs on the signed checkout as before.

Fallback contract: `HybridRetriever.candidates` raises when Postgres or the embedding API fails; the caller
(`Daraji.compare_products`) audits `retrieval/fallback` and keeps the lexical result. It returns None when hybrid
has nothing to add (empty query, color filter, unknown category): plain lexical, no audit. Without an embedder
(no Gemini key) it fuses trigram + lexical only.

pgvector / pg_trgm live in the `extensions` schema and the app's search_path is the app schema only, so every
operator and function below is schema-qualified.
"""

from __future__ import annotations

import asyncio
from typing import Any

from daraji_backend.retrieval.embed import Embedder, vec_literal

Key = tuple[str, str]  # (merchant_id, product_id)
RRF_K = 50
TRGM_MIN_SIM = 0.1  # pg_trgm similarity floor for a trigram candidate
# Cosine floor for a vector candidate. Not calibrated on Georgian yet (AI-32 bake-off needs a key): conservative.
VEC_MIN_SIM = 0.55
MAX_EXTRAS_PER_MERCHANT = 3  # hybrid adds at most this many products the lexical search missed, per merchant
LIMIT = 40
# The merchants' lexical ranker is tuned on the golden set (AI-26): it counts double in the fusion, so trigram and
# vector mostly add candidates rather than reorder what lexical already ranks well.
LEXICAL_WEIGHT = 2.0
# the typed keys merchant search_products returns; extras read via get_product are cut down to these
SUMMARY_KEYS = ("id", "name", "category", "price", "old_price", "in_stock", "delivery_days", "promo_id")

TRGM_SQL = (
    "SELECT merchant_id, product_id FROM product_index"
    " WHERE (%(max_price)s::numeric IS NULL OR price <= %(max_price)s::numeric)"
    " AND (%(category)s::text IS NULL OR category = %(category)s::text)"
    " AND extensions.similarity(search_text, %(q)s) >= %(min_sim)s"
    " ORDER BY extensions.similarity(search_text, %(q)s) DESC, price, merchant_id, product_id"
    f" LIMIT {LIMIT}"
)
VEC_SQL = (
    "SELECT merchant_id, product_id FROM product_index"
    " WHERE embedding IS NOT NULL AND embedding_model = %(model)s"
    " AND (%(max_price)s::numeric IS NULL OR price <= %(max_price)s::numeric)"
    " AND (%(category)s::text IS NULL OR category = %(category)s::text)"
    " AND 1 - (embedding OPERATOR(extensions.<=>) %(qv)s::extensions.halfvec) >= %(min_sim)s"
    " ORDER BY embedding OPERATOR(extensions.<=>) %(qv)s::extensions.halfvec, merchant_id, product_id"
    f" LIMIT {LIMIT}"
)


def rrf(rankings: list[list[Key]], k: int = RRF_K, weights: list[float] | None = None) -> list[Key]:
    """Reciprocal rank fusion: score = sum(w / (k + rank)), rank from 1. Ties keep first-appearance order."""
    scores: dict[Key, float] = {}
    for i, ranking in enumerate(rankings):
        w = weights[i] if weights else 1.0
        for rank, key in enumerate(dict.fromkeys(ranking), 1):
            scores[key] = scores.get(key, 0.0) + w / (k + rank)
    order = {key: i for i, key in enumerate(scores)}
    return sorted(scores, key=lambda key: (-scores[key], order[key]))


def pick_extras(fused: list[Key], lexical: list[Key], per_merchant: int = MAX_EXTRAS_PER_MERCHANT) -> list[Key]:
    """Fused keys the lexical search did not return, best first, at most `per_merchant` per merchant."""
    seen, count, out = set(lexical), {}, []
    for key in fused:
        if key in seen or count.get(key[0], 0) >= per_merchant:
            continue
        count[key[0]] = count.get(key[0], 0) + 1
        out.append(key)
    return out


class HybridRetriever:
    def __init__(
        self,
        db: Any,
        embedder: Embedder | None = None,
        timeout_s: float = 3.0,
        vec_min_sim: float = VEC_MIN_SIM,
        trgm_min_sim: float = TRGM_MIN_SIM,
    ):
        self.db, self.embedder, self.timeout_s = db, embedder, timeout_s
        self.vec_min_sim, self.trgm_min_sim = vec_min_sim, trgm_min_sim

    async def reindex(self, catalogs: dict[str, dict[str, dict]]) -> int:
        from daraji_backend.retrieval.index import reindex_products

        return await reindex_products(self.db, self.embedder, catalogs)

    def _rows(self, query: str, args: dict) -> list[Key]:
        with self.db.lock:
            return [(m, p) for m, p in self.db.conn.execute(query, args).fetchall()]

    async def trigram(self, query: str, max_price: float | None = None, category: str | None = None) -> list[Key]:
        args = {"q": query, "max_price": max_price, "category": category, "min_sim": self.trgm_min_sim}
        return self._rows(TRGM_SQL, args)

    async def vector(self, query: str, max_price: float | None = None, category: str | None = None) -> list[Key]:
        if self.embedder is None:
            return []
        vec = (await asyncio.wait_for(self.embedder.embed([query], "query"), self.timeout_s))[0]
        args = {
            "qv": vec_literal(vec),
            "model": self.embedder.model,
            "max_price": max_price,
            "category": category,
            "min_sim": self.vec_min_sim,
        }
        return self._rows(VEC_SQL, args)

    async def candidates(
        self,
        query: str,
        max_price: float | None = None,
        category: str | None = None,
        color: str | None = None,
        lexical: list[Key] | None = None,
    ) -> list[Key] | None:
        """Fused keys (lexical first-class), or None = nothing to add. Raises on DB / embedding failure."""
        if not query.strip() or color:
            return None  # empty query lists everything already; color aliases are matched by the merchants only
        cat = None
        if category:
            from daraji_backend.merchants.core import _resolve_category

            cat = _resolve_category(category)
            if cat is None:
                return None
        trgm = await self.trigram(query, max_price, cat)
        vec = await self.vector(query, max_price, cat)
        return rrf([lexical or [], trgm, vec], weights=[LEXICAL_WEIGHT, 1.0, 1.0])
