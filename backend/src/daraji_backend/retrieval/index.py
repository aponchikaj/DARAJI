"""Index writers (AI-33/34/35): product_index from typed catalog fields, kb_chunk from docs/kb.

Only typed product fields are indexed (name, category, color, model, tags). Merchant `description` and promo text
never are. A product whose typed text trips the injection filter is skipped and audited. Embeddings are optional:
without an embedder (no Gemini key) or when the embedding call fails, rows are stored without vectors and the
trigram index still works.

`rebuild_indexes` is the single entry point for the orchestrator: call it at startup and right after
`DB.switch_schema` in demo reset when SEARCH_MODE=hybrid. It never raises.
"""

from __future__ import annotations

from typing import Any

from daraji_backend.policy import injection
from daraji_backend.retrieval.embed import TABLE_DIMS, Embedder, vec_literal

TYPED_FIELDS = ("name", "category", "color", "model")
MAX_SEARCH_TEXT = 400
MERCHANT_IDS = ("merchant_a", "merchant_b", "merchant_c")

UPSERT_PRODUCT = (
    "INSERT INTO product_index (merchant_id, product_id, name, category, color, model, price, search_text,"
    " embedding, embedding_model, dims, indexed_at)"
    " VALUES (%(merchant_id)s, %(product_id)s, %(name)s, %(category)s, %(color)s, %(model)s, %(price)s,"
    " %(search_text)s, %(embedding)s::extensions.halfvec, %(embedding_model)s, %(dims)s, now())"
    " ON CONFLICT (merchant_id, product_id) DO UPDATE SET name = excluded.name, category = excluded.category,"
    " color = excluded.color, model = excluded.model, price = excluded.price, search_text = excluded.search_text,"
    " embedding = excluded.embedding, embedding_model = excluded.embedding_model, dims = excluded.dims,"
    " indexed_at = now()"
)
DELETE_STALE = "DELETE FROM product_index WHERE merchant_id = %s AND NOT (product_id = ANY(%s))"


def product_search_text(p: dict) -> str | None:
    """Typed fields joined, or None when the typed text tries to instruct the agent (then it is not indexed)."""
    if injection.typed_hits(p):
        return None
    tags = [t for t in p.get("tags") or [] if isinstance(t, str) and injection.scan(t).clean]
    parts = [p.get(f) for f in TYPED_FIELDS if isinstance(p.get(f), str)] + tags
    words = dict.fromkeys(x.strip() for x in parts if x and x.strip())
    return " ".join(words)[:MAX_SEARCH_TEXT]


async def _vectors(embedder: Embedder | None, texts: list[str], audit: Any, what: str) -> list[str | None]:
    """pgvector literals, or None per row when there is no usable embedder (logged, never raised)."""
    if embedder is None or not texts:
        return [None] * len(texts)
    if embedder.dims != TABLE_DIMS:
        if audit is not None:
            audit.append(None, "retrieval", "fallback", {"index": what, "reason": f"dims {embedder.dims} != 768"})
        return [None] * len(texts)
    try:
        vecs = await embedder.embed(texts, "document")
    except Exception as exc:  # outage, quota, bad key: keep the trigram index
        if audit is not None:
            audit.append(None, "retrieval", "fallback", {"index": what, "reason": type(exc).__name__})
        return [None] * len(texts)
    return [vec_literal(v) for v in vecs]


async def reindex_products(db: Any, embedder: Embedder | None, catalogs: dict[str, dict[str, dict]]) -> int:
    """Upsert one row per clean product, drop rows no longer in a merchant's catalog. Returns rows written."""
    audit = getattr(db, "audit", None)
    rows, skipped = [], []
    for mid, catalog in catalogs.items():
        for pid, p in catalog.items():
            text = product_search_text(p)
            if text is None:
                skipped.append(f"{mid}:{pid}")
                continue
            rows.append(
                {
                    "merchant_id": mid,
                    "product_id": pid,
                    "name": p.get("name") or "",
                    "category": p.get("category") or "",
                    "color": p.get("color"),
                    "model": p.get("model"),
                    "price": p.get("price") or 0,
                    "search_text": text,
                }
            )
    vecs = await _vectors(embedder, [r["search_text"] for r in rows], audit, "product_index")
    for r, v in zip(rows, vecs, strict=True):
        r |= {"embedding": v, "embedding_model": embedder.model if v else None, "dims": TABLE_DIMS if v else None}
    with db.transaction():
        for r in rows:
            db.conn.execute(UPSERT_PRODUCT, r)
        for mid in catalogs:
            db.conn.execute(DELETE_STALE, (mid, [r["product_id"] for r in rows if r["merchant_id"] == mid]))
    if skipped and audit is not None:
        audit.append(None, "retrieval", "index_skipped", {"keys": skipped, "reason": "injection filter"})
    return len(rows)


def local_catalogs(merchant_ids: tuple[str, ...] = MERCHANT_IDS) -> dict[str, dict[str, dict]]:
    """The merchants' JSON catalogs (the same source the Inspector wiring uses). Missing files are skipped."""
    from daraji_backend.merchants.core import DATA_DIR, MerchantCore

    return {m: MerchantCore(m).catalog for m in merchant_ids if (DATA_DIR / f"{m}.json").exists()}


async def rebuild_indexes(
    db: Any,
    embedder: Embedder | None,
    catalogs: dict[str, dict[str, dict]] | None = None,
    with_kb: bool = True,
) -> dict:
    """Rebuild product_index (and kb_chunk). Never raises: failures are audited and returned in `errors`."""
    from daraji_backend.retrieval import kb

    out: dict[str, Any] = {"products": 0, "kb": 0, "errors": []}
    audit = getattr(db, "audit", None)
    try:
        out["products"] = await reindex_products(db, embedder, catalogs if catalogs is not None else local_catalogs())
    except Exception as exc:
        out["errors"].append(f"product_index: {type(exc).__name__}")
    if with_kb:
        try:
            out["kb"] = await kb.reindex_kb(db, embedder)
        except Exception as exc:
            out["errors"].append(f"kb_chunk: {type(exc).__name__}")
    if out["errors"] and audit is not None:
        try:
            audit.append(None, "retrieval", "index_failed", {"errors": out["errors"]})
        except Exception:  # the audit itself is down: the caller still gets the errors
            pass
    return out
