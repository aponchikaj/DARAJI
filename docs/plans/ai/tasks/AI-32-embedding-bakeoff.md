# AI-32 Embedding bake-off on the golden set Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Choose the embedding model for AI-33/34/35 with data: recall@3 and MRR of `gemini-embedding-001` (768 dims), Jina v3 and BGE-M3 on the AI-27 golden set, with a stated reason and a similarity threshold for "nothing relevant".

**Architecture:** There is no embedding code today (`rg -n embed backend/src` is empty). Provider-specific code stays in `agent/llm.py` (CLAUDE.md), so a small `GeminiEmbedder` class is added there next to `GeminiLLM` (same lazy `client` pattern, `llm.py:322-335`). The bake-off script `backend/scripts/embed_bakeoff.py` is the only caller. It builds the document corpus from the typed catalog fields of both merchants (`MerchantCore.catalog`: name, category, color, model, tags; never `description`, same rule as `policy/injection.py:_typed`), embeds the queries of `backend/tests/retrieval/golden.json`, ranks by cosine and prints a markdown table. Pure metric functions live in the script module so a plain pytest covers them offline. Jina is called over `httpx` (already a dependency); BGE-M3 runs locally through `uv run --with sentence-transformers` and is NOT added to `pyproject.toml`.

**Tech Stack:** google-genai (`client.aio.models.embed_content`, `types.EmbedContentConfig(task_type, output_dimensionality)`, fields verified in the installed SDK), httpx, pytest + pytest-asyncio.

**Spec:** `docs/research/ai-agent/TASKS.md` AI-32; `02-rag-and-retrieval.md` sections 2 and 6.

## Global Constraints

- No real money, no secrets in the repo: `GEMINI`/`JINA_API_KEY` come from `backend/.env.local` or the shell only. Results table contains no keys.
- Merchant `description` is never embedded or indexed.
- New settings (`EMBEDDING_MODEL`, `EMBEDDING_DIMS`) go through `config.Settings` and `backend/.env.example` in the same commit. No `contracts.py` change, no migration in this task.
- `gemini-embedding-001` truncated vectors must be L2-normalized by us (docs requirement); store `embedding_model` and `dims` with every vector later (AI-33).
- Ruff clean: `cd backend && uv run ruff check . && uv run ruff format --check .`.

## Interfaces

- Produces (`agent/llm.py`): `class GeminiEmbedder: __init__(self, model: str, api_key: str, dims: int = 768)`, `async embed(self, texts: list[str], task: Literal["query", "document"]) -> list[list[float]]`; `def make_embedder(s: Settings = settings) -> GeminiEmbedder`.
- Produces (`scripts/embed_bakeoff.py`): `normalize(v) -> list[float]`, `rank_by_cosine(q: list[float], docs: dict[str, list[float]]) -> list[tuple[str, float]]`, `recall_at_k(got, expected, k=3) -> float`, `mrr(got, expected) -> float`, `main()`.
- Consumes: `tests/retrieval/golden.json` (`queries[].q`, `.kind`, `.expected{merchant_id: [product ids]}`), `MerchantCore("merchant_a"|"merchant_b").catalog`.

---

### Task 1: Metrics and ranking (pure, offline)

**Files:** Create `backend/scripts/embed_bakeoff.py`, `backend/tests/retrieval/test_bakeoff_metrics.py`

- [ ] **Step 1: Failing test**

```python
from scripts.embed_bakeoff import mrr, normalize, rank_by_cosine, recall_at_k


def test_recall_matches_ai27_definition():
    # same formula as tests/retrieval/test_search_quality.py::_recall_at_3
    assert recall_at_k(["a", "b", "c", "d"], ["a", "d"], k=3) == 0.5
    assert recall_at_k(["x"], ["a"], k=3) == 0.0


def test_mrr_is_reciprocal_rank_of_first_hit():
    assert mrr(["x", "a", "b"], ["a", "b"]) == 0.5
    assert mrr(["x", "y"], ["a"]) == 0.0


def test_rank_by_cosine_orders_and_normalizes():
    docs = {"far": normalize([0.0, 1.0]), "near": normalize([5.0, 1.0])}
    ranked = rank_by_cosine(normalize([1.0, 0.0]), docs)
    assert [k for k, _ in ranked] == ["near", "far"]
    assert abs(sum(x * x for x in normalize([3.0, 4.0])) - 1) < 1e-9
```

- [ ] **Step 2:** `cd backend && uv run pytest tests/retrieval/test_bakeoff_metrics.py -q` -> FAIL (`ModuleNotFoundError: scripts.embed_bakeoff`).
- [ ] **Step 3: Implement** the four pure functions in `scripts/embed_bakeoff.py` (`math.sqrt`, dot product of normalized vectors; `recall_at_k = len(set(got[:k]) & set(expected)) / min(len(expected), k)`; `mrr` loops `enumerate(got, 1)`).
- [ ] **Step 4:** run again -> PASS.
- [ ] **Step 5:** `git -c commit.gpgsign=false commit -m "AI-32: bake-off metrics (recall@k, MRR, cosine ranking)"`

### Task 2: GeminiEmbedder in agent/llm.py

**Files:** Modify `backend/src/daraji_backend/agent/llm.py`, `backend/src/daraji_backend/config.py`, `backend/.env.example`; Create `backend/tests/test_embedder.py`

- [ ] **Step 1: Failing test** (fake client, same style as `tests/test_llm_gemini.py`)

```python
from types import SimpleNamespace as NS

from daraji_backend.agent.llm import GeminiEmbedder


async def test_embed_sets_task_type_dims_and_normalizes():
    calls = []

    async def embed_content(*, model, contents, config):
        calls.append((model, list(contents), config))
        return NS(embeddings=[NS(values=[3.0, 4.0, 0.0, 0.0]) for _ in contents])

    e = GeminiEmbedder(model="gemini-embedding-001", api_key="k", dims=2)
    e._client = NS(aio=NS(models=NS(embed_content=embed_content)))
    out = await e.embed(["ა", "ბ"], task="document")
    assert out == [[0.6, 0.8], [0.6, 0.8]]
    assert calls[0][2].task_type == "RETRIEVAL_DOCUMENT" and calls[0][2].output_dimensionality == 2
    await e.embed(["q"], task="query")
    assert calls[1][2].task_type == "RETRIEVAL_QUERY"
```

- [ ] **Step 2:** run `uv run pytest tests/test_embedder.py -q` -> FAIL (ImportError).
- [ ] **Step 3: Implement.** `GeminiEmbedder` with lazy `client` copied from `GeminiLLM.client` (`llm.py:322-335`, raises `LLMAuth(NO_KEY_KA)` without a key). `embed` batches 100 texts per call, wraps the SDK call in `_bounded(..., LLM_CALL_TIMEOUT_S)` and maps SDK errors with the same helper `GeminiLLM` uses for `google.genai.errors` (`llm.py:352`: copy its mapping; verify the helper name before reuse). Slice `values[:dims]`, then L2-normalize. Settings: `EMBEDDING_MODEL: str = "gemini-embedding-001"`, `EMBEDDING_DIMS: int = Field(768, gt=0)`; `make_embedder` reuses `LLM_API_KEY` when `LLM_PROVIDER == "gemini"`. Add both vars to `backend/.env.example`.
- [ ] **Step 4:** PASS, plus `uv run pytest tests/test_config.py -q` (config test may enumerate fields; update if it does).
- [ ] **Step 5:** commit `AI-32: GeminiEmbedder (task types, MRL dims, L2 normalization)`.

### Task 3: The bake-off run and the decision

**Files:** Modify `backend/scripts/embed_bakeoff.py`; Create `docs/research/ai-agent/06-embedding-bakeoff.md`

- [ ] **Step 1:** `main()` with `--models gemini,jina,bge-m3` (default `gemini`). Corpus text per product = `" ".join([name, category, color, model, *tags])` keyed `merchant_id:product_id`. For each golden query with non-empty `expected`, relevant keys = `{f"{mid}:{pid}"}` over all merchants; rank all 10 docs; collect recall@3 and MRR. For `kind == "negative"` queries record the top-1 cosine instead.
- [ ] **Step 2:** Jina: `POST https://api.jina.ai/v1/embeddings` with `{"model": "jina-embeddings-v3", "task": "retrieval.query" | "retrieval.passage", "dimensions": 768, "input": [...]}`, `Authorization: Bearer $JINA_API_KEY`. Verify the field names against the current Jina docs before running (they are not verified here). BGE-M3: `uv run --with sentence-transformers python -m scripts.embed_bakeoff --models bge-m3` using `SentenceTransformer("BAAI/bge-m3")`, `normalize_embeddings=True`.
- [ ] **Step 3:** Run `cd backend && uv run python -m scripts.embed_bakeoff --models gemini,jina,bge-m3 | tee bakeoff.out.md` (untracked scratch file; delete after copying the table). A model whose key is missing is reported `skipped`, not failed.
- [ ] **Step 4:** Write `docs/research/ai-agent/06-embedding-bakeoff.md`: table (model, dims, recall@3, MRR, top-1 negative cosine max, positive cosine min), date, the chosen model with the reason (recall first, then same-key cost, then latency), and the negative-threshold value AI-34/35 will use (midpoint between max negative top-1 and min positive top-1; state it is calibrated on 10 products and 30 queries, so weak).
- [ ] **Step 5:** If the winner is not `gemini-embedding-001`, change the `EMBEDDING_MODEL` default and add `JINA_API_KEY` handling in a follow-up; otherwise leave defaults. Commit `AI-32: embedding bake-off results and decision`.

## Acceptance criteria

- [ ] `docs/research/ai-agent/06-embedding-bakeoff.md` committed with the table and the stated reason.
- [ ] `uv run pytest tests/retrieval tests/test_embedder.py -q` passes offline (no key).
- [ ] `uv run ruff check .` clean.

## Risks

- Georgian scores for Gemini embeddings are unpublished (research doc section 2): the bake-off is the only evidence; with 10 documents recall@3 saturates (any 3 of 10 is 30% by chance, but headphone queries have 6-7 relevant docs). Say this in the results doc; do not over-claim.
- `gemini-embedding-001` and `-2` spaces are incompatible: record the model in the doc and later in every row (AI-33).
- Free-tier rate limits on embeddings: batch in one call per model; the corpus is 10 texts.
- Owner notes: `backend/` is Nika's folder; the `llm.py` edit is additive. No `contracts.py` change. Owner: Lazare, notify Nika before merging to `main`.
