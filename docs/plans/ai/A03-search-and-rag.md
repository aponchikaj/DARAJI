# A03 Product search and retrieval (RAG)

> **For agentic workers:** use subagent-driven-development or executing-plans; steps use checkboxes.

**Goal:** Georgian, English and transliterated queries find the right products; the agent can read promo terms and answer common questions; later, hybrid semantic search and a cited knowledge base.

**Architecture (now):** lexical, not vector: `MerchantCore.search_products` normalizes, strips Georgian suffixes, expands an alias table (airpods/ეარპოდსი, bluetooth/ბლუთუზი, ...), scores name > tags > category and supports `category` / `color` filters. A 30-query golden set guards it. **Later:** `gemini-embedding-001` (768-dim) after a bake-off, `daraji.product_index` with pgvector `halfvec` + `pg_trgm`, Reciprocal Rank Fusion, a `kb_chunk` table with an `answer_question` tool that cites `[kb:id]`.

**Spec:** `docs/research/ai-agent/02-rag-and-retrieval.md`, tasks AI-26..AI-36.

## Global constraints

- Merchant `description` is never indexed or embedded (injection surface); only typed fields.
- Live price and stock always come from the merchant MCP, never from an index.
- Schema changes only as SQL files in `supabase/migrations/` registered in `daraji_admin.schema_steps`; RLS on.

## Tasks

- [x] **AI-26** Georgian-aware scored search (merchants/core.py).
- [x] **AI-27** Golden set `tests/retrieval/golden.json` + recall@3 test (>= 0.9, negatives empty).
- [x] **AI-28** `category` / `color` filters (core, MCP tool, compare_products, agent tool schema).
- [x] **AI-29** Promo terms tool for the agent (typed fields; text spotlighted or quarantined).
- [x] **AI-30** Spotlighting wrapper `agent/spotlight.py` on description and promo text.
- [x] **AI-31** FAQ in the system prompt (hold, timers, photo check, return rights marked "not legal advice", human escalation).
- [ ] **AI-32** Embedding bake-off: gemini-embedding-001 vs Jina v3 vs BGE-M3 on the golden set (recall@3, MRR). Script `backend/scripts/embed_bakeoff.py`.
- [ ] **AI-33** Migration `product_index` (pgvector halfvec(768) + pg_trgm; no HNSW below about 10k rows).
- [ ] **AI-34** Hybrid search with RRF behind `search_products`, falling back to the lexical matcher if DB or embeddings are down.
- [ ] **AI-35** Knowledge base (`docs/kb/*.md` chunked by article / FAQ pair) + `answer_question` tool + citation chip in the chat UI. Verify the 14-day withdrawal rule on matsne.gov.ge before writing it.
- [ ] **AI-36** Faithfulness judge for KB answers in CI.

## Verify

```bash
cd backend && uv run pytest -q tests/retrieval tests/test_search_quality.py
```
