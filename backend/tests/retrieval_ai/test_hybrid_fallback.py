"""AI-34: compare_products with SEARCH_MODE=hybrid. Default lexical path unchanged; outages fall back, audited."""

from __future__ import annotations

from daraji_backend.retrieval.hybrid import SUMMARY_KEYS, HybridRetriever
from tests.retrieval_ai.fake_embedder import DownEmbedder, FakeEmbedder


def _ids(out):
    return [(i["merchant_id"], i["product_id"]) for i in out["items"]]


async def test_default_mode_ignores_a_retriever(h):
    baseline = await h.service.compare_products("ყურსასმენი")
    assert h.service.s.SEARCH_MODE == "lexical"
    h.service.retriever = HybridRetriever(h.service.db, DownEmbedder(), timeout_s=1)
    assert _ids(await h.service.compare_products("ყურსასმენი")) == _ids(baseline)
    assert not any(e["actor"] == "retrieval" for e in h.service.audit.entries())


async def test_embedding_outage_falls_back_to_lexical_and_audits(h):
    baseline = await h.service.compare_products("ყურსასმენი")
    h.service.s.SEARCH_MODE = "hybrid"
    h.service.retriever = HybridRetriever(h.service.db, DownEmbedder(), timeout_s=1)
    out = await h.service.compare_products("ყურსასმენი")
    assert _ids(out) == _ids(baseline)
    assert any(e["action"] == "fallback" and e["actor"] == "retrieval" for e in h.service.audit.entries())


async def test_hybrid_extras_are_typed_summary_only(h):
    h.service.s.SEARCH_MODE = "hybrid"
    r = HybridRetriever(h.service.db, FakeEmbedder(), timeout_s=1)
    h.service.retriever = r
    await r.reindex({m: c.catalog for m, c in h.cores.items()})
    lexical = await h.service.compare_products("ყურსასმენის ქეისი")
    h.service.s.SEARCH_MODE = "lexical"
    base = await h.service.compare_products("ყურსასმენის ქეისი")
    assert set(_ids(base)) <= set(_ids(lexical))  # hybrid only adds
    allowed = {
        "merchant_id", "merchant_name", "product_id", "name", "category", "price", "old_price",
        "claimed_discount_pct", "real_discount_pct", "median_30d", "discount_honest", "in_stock_claimed",
        "delivery_days", "promo_id",
    }  # fmt: skip
    assert all(set(i) == allowed for i in lexical["items"])
    assert "description" not in SUMMARY_KEYS


async def test_extras_respect_max_price_and_blocked_merchants(h):
    h.service.s.SEARCH_MODE = "hybrid"
    r = HybridRetriever(h.service.db, FakeEmbedder(), timeout_s=1, vec_min_sim=0.0, trgm_min_sim=0.0)
    h.service.retriever = r
    await r.reindex({m: c.catalog for m, c in h.cores.items()})
    h.service.gateway.blocked_merchants.add("merchant_b")
    out = await h.service.compare_products("ყურსასმენი", max_price=60)
    assert out["items"] and all(i["price"] <= 60 for i in out["items"])
    assert all(i["merchant_id"] != "merchant_b" for i in out["items"])
