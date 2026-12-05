"""AI-32: embedding bake-off on the AI-27 golden set (tests/retrieval/golden.json). NEEDS A KEY to run.

    cd backend && uv run python -m scripts.embed_bakeoff                    # gemini (LLM_API_KEY, LLM_PROVIDER=gemini)
    cd backend && uv run python -m scripts.embed_bakeoff --models gemini,jina   # + JINA_API_KEY from the shell
    cd backend && uv run --with sentence-transformers python -m scripts.embed_bakeoff --models bge-m3

Corpus: typed catalog fields of every merchant (name, category, color, model, tags; never `description`), keyed
"merchant_id:product_id". For each golden query with expected products, all documents are ranked by cosine and
recall@3 / MRR are computed against the expected keys of all merchants; for negative queries the top-1 cosine is
recorded (input for the "nothing relevant" threshold). A model without a key is reported `skipped`, not failed.
Prints a markdown table; no keys are printed. The pure metric functions are tested offline
(tests/retrieval_ai/test_bakeoff_metrics.py).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
from collections.abc import Awaitable, Callable
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
GOLDEN = BACKEND / "tests" / "retrieval" / "golden.json"
DIMS = 768

EmbedFn = Callable[[list[str], str], Awaitable[list[list[float]]]]


# --- pure metrics -------------------------------------------------------------------------------------------


def normalize(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v] if n else list(v)


def rank_by_cosine(q: list[float], docs: dict[str, list[float]]) -> list[tuple[str, float]]:
    """Vectors are expected L2-normalized: cosine = dot product. Ties keep insertion order."""
    scored = [(k, sum(a * b for a, b in zip(q, v, strict=False))) for k, v in docs.items()]
    return sorted(scored, key=lambda kv: -kv[1])


def recall_at_k(got: list[str], expected: list[str], k: int = 3) -> float:
    """Same formula as tests/retrieval/test_search_quality.py::_recall_at_3."""
    if not expected:
        return 0.0
    return len(set(got[:k]) & set(expected)) / min(len(expected), k)


def mrr(got: list[str], expected: list[str]) -> float:
    want = set(expected)
    for i, key in enumerate(got, 1):
        if key in want:
            return 1.0 / i
    return 0.0


# --- corpus ---------------------------------------------------------------------------------------------------


def corpus() -> dict[str, str]:
    from daraji_backend.retrieval.index import local_catalogs, product_search_text

    out = {}
    for mid, catalog in local_catalogs().items():
        for pid, p in catalog.items():
            text = product_search_text(p)  # typed fields only; None = injection filter hit
            if text:
                out[f"{mid}:{pid}"] = text
    return out


def golden() -> list[dict]:
    return json.loads(GOLDEN.read_text(encoding="utf-8"))["queries"]


# --- providers ---------------------------------------------------------------------------------------------


def gemini_embed() -> EmbedFn | None:
    from daraji_backend.config import Settings
    from daraji_backend.retrieval.embed import make_embedder

    s = Settings()
    s.SEARCH_EMBED_TIMEOUT_S = 60
    e = make_embedder(s)
    return None if e is None else e.embed


def jina_embed() -> EmbedFn | None:
    key = os.environ.get("JINA_API_KEY")
    if not key:
        return None
    import httpx

    async def embed(texts: list[str], task: str) -> list[list[float]]:
        body = {
            "model": "jina-embeddings-v3",
            "task": "retrieval.query" if task == "query" else "retrieval.passage",
            "dimensions": DIMS,
            "input": texts,
        }
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.post("https://api.jina.ai/v1/embeddings", json=body, headers={"Authorization": f"Bearer {key}"})
            r.raise_for_status()
            return [normalize(d["embedding"]) for d in r.json()["data"]]

    return embed


def bge_embed() -> EmbedFn | None:
    try:
        from sentence_transformers import SentenceTransformer  # type: ignore[import-not-found]
    except ImportError:
        return None
    model = SentenceTransformer("BAAI/bge-m3")

    async def embed(texts: list[str], task: str) -> list[list[float]]:
        return [list(map(float, v)) for v in model.encode(texts, normalize_embeddings=True)]

    return embed


PROVIDERS: dict[str, Callable[[], EmbedFn | None]] = {"gemini": gemini_embed, "jina": jina_embed, "bge-m3": bge_embed}


async def evaluate(embed: EmbedFn) -> dict:
    docs_text = corpus()
    keys = list(docs_text)
    doc_vecs = dict(zip(keys, await embed([docs_text[k] for k in keys], "document"), strict=True))
    cases = golden()
    q_vecs = await embed([c["q"] for c in cases], "query")
    recalls, mrrs, neg_top, pos_top = [], [], [], []
    for case, qv in zip(cases, q_vecs, strict=True):
        ranked = rank_by_cosine(qv, doc_vecs)
        expected = [f"{m}:{p}" for m, pids in case["expected"].items() for p in pids]
        if not expected:
            neg_top.append(ranked[0][1])
            continue
        got = [k for k, _ in ranked]
        recalls.append(recall_at_k(got, expected))
        mrrs.append(mrr(got, expected))
        pos_top.append(ranked[0][1])
    return {
        "recall@3": sum(recalls) / len(recalls),
        "mrr": sum(mrrs) / len(mrrs),
        "neg_top1_max": max(neg_top) if neg_top else None,
        "pos_top1_min": min(pos_top) if pos_top else None,
        "queries": len(recalls),
        "negatives": len(neg_top),
    }


def _fmt(x: float | None) -> str:
    return "-" if x is None else f"{x:.3f}"


async def run(models: list[str]) -> str:
    lines = [
        "| model | dims | recall@3 | MRR | neg top-1 max | pos top-1 min | status |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for name in models:
        embed = PROVIDERS[name]()
        if embed is None:
            lines.append(f"| {name} | {DIMS} | - | - | - | - | skipped (no key / package) |")
            continue
        try:
            r = await evaluate(embed)
        except Exception as exc:  # report, never crash the table
            lines.append(f"| {name} | {DIMS} | - | - | - | - | failed: {type(exc).__name__} |")
            continue
        lines.append(
            f"| {name} | {DIMS} | {_fmt(r['recall@3'])} | {_fmt(r['mrr'])} | {_fmt(r['neg_top1_max'])} "
            f"| {_fmt(r['pos_top1_min'])} | ok ({r['queries']} q, {r['negatives']} neg) |"
        )
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--models", default="gemini", help="comma-separated: " + ",".join(PROVIDERS))
    names = [m.strip() for m in ap.parse_args().models.split(",") if m.strip()]
    unknown = [m for m in names if m not in PROVIDERS]
    if unknown:
        raise SystemExit(f"unknown models: {unknown}")
    print(asyncio.run(run(names)))


if __name__ == "__main__":
    main()
