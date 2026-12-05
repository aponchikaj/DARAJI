# AI-35 Knowledge base with citations: answer_question tool Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the hardcoded FAQ block in the system prompt with cited answers: the agent calls `answer_question`, gets chunk IDs from a git-reviewed knowledge base, cites them as `[kb:id]`, says "not in my sources" when nothing scores, and the chat shows a citation chip. Georgian and English both work.

**Architecture:** Content lives in `docs/kb/*.md` (committed, reviewed: the only trusted retrieval text; never merchant or user uploads). A loader parses it into chunks and upserts `kb_chunk` rows (new migration step 120, after AI-33's 110, same pattern as AI-33: `supabase/migrations/20261206100000_kb_chunk.sql`, `insert into daraji_admin.schema_steps ... (120, 'kb_chunk', $ddl$ ... $ddl$)`, RLS on, API roles revoked). Retrieval reuses AI-34's pieces (`retrieval/store.py` query style with schema-qualified `extensions.` operators, `rrf`); with no embedder it degrades to trigram only. `agent/shopper.py` gets a new tool `answer_question` (five-part description like the others: When / Prerequisite / Returns / Errors), a per-turn set `Session.kb_ids`, and a post-check on the final reply that strips `[kb:...]` markers not retrieved this turn (audit `kb_invalid_citation`). `orchestrator/app.py` gets `GET /api/kb/{chunk_id}` (typed chunk for the chip). Frontend: pure `splitCitations`, a `CitationChip` and a `KbChunk` Zod schema. The FAQ block in `SYSTEM` stays as the fallback when `KB_ENABLED=false`; `prompt_sha` (`agent/prompt_version.py`) changes automatically and is audited per call.

**Tech Stack:** Postgres (pg_trgm, halfvec), psycopg 3, FastAPI, React + TanStack Query + Zod + shadcn Dialog/Badge, vitest, pytest.

**Spec:** `TASKS.md` AI-35; `02-rag-and-retrieval.md` sections 5 and 7. Depends on AI-33 (extensions, pattern) and AI-32 (model, negative threshold).

## Global Constraints

- LLM never moves money; `answer_question` is read-only and cannot touch mandates, merchants or Policy. No `contracts.py` change (the chip payload is a new API shape, defined in Zod and a plain dict).
- KB text is trusted only because it is committed by the team: no ingestion endpoint. Merchant `description` never enters `kb_chunk` or its index.
- Not legal advice: every legal chunk states the source and `verified`; unverified legal figures must not be asserted. The 14-day distance-selling claim in the research doc is from a secondary summary: before shipping set `verified: true` only after a human reads the primary text (matsne.gov.ge, `https://www.matsne.gov.ge/en/document/view/5420598?publication=0`).
- Frontend: shadcn first, Tailwind tokens, Zod at the boundary, i18n `ka.ts` and `en.ts` same keys (`dict.test.ts` enforces), render model text as React text nodes only (AI-45), `npm run build` and `npm run lint` pass.
- Georgian stays Mkhedruli (team decision), `lang="ka"` via `<Ka>`.
- Settings `KB_ENABLED: bool = False` in `config.py` and `backend/.env.example`.

## Interfaces

- Produces (backend): `retrieval/kb.py`: `load_kb(dir: Path) -> list[KbChunk]` (`KbChunk(chunk_id, doc_id, title, text_ka, summary_en, source_url, checked_at, verified)`), `class KbStore(db, embedder | None)` with `async upsert(chunks)`, `async search(question: str, k: int = 3) -> list[KbHit]`, `get(chunk_id) -> KbChunk | None`; `validate_citations(reply: str, allowed: set[str]) -> tuple[str, list[str], list[str]]` (clean reply, valid ids, invalid ids); tool `answer_question(question: str)` returning `{ok, chunks: [{id, title, text, summary_en}], say?: str}`; `GET /api/kb/{chunk_id}`.
- Produces (frontend): `splitCitations(text): Array<{kind: "text"; value: string} | {kind: "cite"; id: string}>`, `KbChunk` Zod, `api.kbChunk(id)`, `useKbChunk(id)`, `CitationChip`.

---

### Task 1: KB format and loader

**Files:** Create `docs/kb/tbc-hold.md`, `docs/kb/consumer-rights.md`, `docs/kb/photo-check.md`, `docs/kb/timers.md`, `backend/src/daraji_backend/retrieval/kb.py`, `backend/tests/retrieval/test_kb_loader.py`

Format: front matter `doc_id, title, source_url, checked_at (YYYY-MM-DD), verified (true|false)`; each chunk starts with `## [chunk-id] Title`, Georgian body, then a line `en: <English summary>`; body at most 800 characters (characters, not tokens).

- [ ] **Step 1: Failing test**

```python
from pathlib import Path

from daraji_backend.retrieval.kb import load_kb

KB = Path(__file__).resolve().parents[3] / "docs" / "kb"


def test_every_chunk_is_bilingual_short_unique_and_sourced():
    chunks = load_kb(KB)
    assert len(chunks) >= 12
    ids = [c.chunk_id for c in chunks]
    assert len(ids) == len(set(ids))
    for c in chunks:
        assert any("ა" <= ch <= "ჰ" for ch in c.text_ka), c.chunk_id
        assert c.summary_en.strip() and len(c.text_ka) <= 800 and len(c.summary_en) <= 800
        assert c.source_url and c.checked_at


def test_verified_flag_comes_from_front_matter():
    by_doc = {c.doc_id: c.verified for c in load_kb(KB)}
    assert by_doc["tbc-hold"] is True  # facts from CLAUDE.md and the TBC docs
    assert by_doc["consumer-rights"] is False  # stays false until a human reads the primary law text
```

- [ ] **Step 2:** `cd backend && uv run pytest tests/retrieval/test_kb_loader.py -q` -> FAIL (ImportError). **Step 3:** author the four docs from facts already in the repo: TBC preAuth and completion rules (`CLAUDE.md`, "TBC Checkout"), timers (`HOLD_MAX_DAYS`, `AUTO_CAPTURE_HOURS` in `config.py`), photo check and settlement (`policy/settlement.py`), and the FAQ lines in `agent/shopper.py:SYSTEM`. Consumer-rights chunks start with `verified: false`. Implement `load_kb` (regex `^## \[([a-z0-9-]{3,60})\] (.+)$`, split the body at the `en:` line, raise `ValueError` on missing parts). **Step 4:** PASS. **Step 5:** commit `AI-35: KB documents and loader`.

### Task 2: kb_chunk table and search

**Files:** Create `supabase/migrations/20261206100000_kb_chunk.sql`; Modify `backend/tests/test_schema_install.py` (`TABLES`), `backend/tests/test_db_security.py` (`APP_TABLES`); Create `backend/tests/retrieval/kb_golden.json`, `backend/tests/retrieval/test_kb_search.py`

- [ ] **Step 1:** Add `"kb_chunk"` to both table constants and write `test_kb_search.py` (fixture `pg_schema`, `DB`, `KbStore(db, None)`, load and upsert `docs/kb`). `kb_golden.json` shape: `{"queries": [{"q": "სად არის ჩემი ფული?", "lang": "ka", "expected": ["tbc-hold-where-money"]}, {"q": "how long is the hold if nothing arrives", "lang": "en", "expected": ["timers-no-delivery"]}, ...]}`; 20 entries (10 ka, 10 en) written after Task 1 so ids exist; generate the id list with `uv run python -c "from daraji_backend.retrieval.kb import load_kb; ..."`. Tests: trigram-only recall@3 over the set >= 0.9 (if English queries fail trigram-only because chunk text is Georgian, index `search_text` = title + text_ka + summary_en so English terms match); an off-topic question ("what is the weather") returns `[]`.
- [ ] **Step 2:** FAIL. **Step 3:** migration step 120: `kb_chunk(chunk_id text primary key check (chunk_id ~ '^[a-z0-9-]{3,60}$'), doc_id text not null, title text not null, text_ka text not null check (char_length(text_ka) <= 800), summary_en text not null check (char_length(summary_en) <= 800), source_url text not null, checked_at date not null, verified boolean not null default false, search_text text not null, embedding extensions.halfvec(768), embedding_model text, dims int check (dims = 768))`, trigram GIN index, `enable row level security`, revoke block (copy AI-33). `KbStore.search`: trigram query plus, when an embedder exists, vector query, fused with `rrf`; drop hits below the AI-32 negative threshold (trigram `similarity < 0.12` and no vector hit).
- [ ] **Step 4:** `supabase db reset`, tests PASS. **Step 5:** commit `AI-35: kb_chunk table, loader script and hybrid KB search`.

### Task 3: answer_question tool and citation post-check

**Files:** Modify `backend/src/daraji_backend/agent/shopper.py` (`TOOLS`, `_t_answer_question`, `Session.kb_ids`, post-check in `_chat`, `SYSTEM`), `orchestrator/app.py` (endpoint), `config.py`; Create `backend/tests/test_kb_citations.py`

- [ ] **Step 1: Failing test** (scripted LLM pattern from `tests/test_shopper.py`)

```python
from pathlib import Path
from types import SimpleNamespace as NS

from daraji_backend.agent.shopper import Shopper
from daraji_backend.retrieval.kb import KbStore, load_kb, validate_citations

KB = Path(__file__).resolve().parents[2] / "docs" / "kb"


def tool(name, **inp):
    return NS(type="tool_use", id=f"tu_{name}", name=name, input=inp)


def msg(*blocks, stop="tool_use"):
    return NS(content=list(blocks), stop_reason=stop)


class ScriptedLLM:
    def __init__(self, steps):
        self.steps, self.results = list(steps), []

    async def chat(self, *, system, messages, tools):
        if isinstance(messages[-1]["content"], list):
            self.results.append(messages[-1]["content"])
        return self.steps.pop(0)


def test_unknown_marker_is_stripped_and_reported():
    reply = "ბლოკი თავისით იხსნება [kb:timers-no-delivery] [kb:made-up]"
    clean, ok, bad = validate_citations(reply, {"timers-no-delivery"})
    assert ok == ["timers-no-delivery"] and bad == ["made-up"] and "made-up" not in clean


async def test_unrelated_question_gets_no_chunks_and_bogus_marker_is_stripped(h):
    kb = KbStore(h.service.db, None)
    await kb.upsert(load_kb(KB))
    h.service.kb, h.service.s.KB_ENABLED = kb, True
    llm = ScriptedLLM(
        [
            msg(tool("answer_question", question="what is the weather in Paris")),
            msg(NS(type="text", text="ამის შესახებ ინფორმაცია არ მაქვს [kb:made-up]"), stop="end_turn"),
        ]
    )
    out = await Shopper(h.service, llm).chat("s-kb", "what is the weather in Paris", "en")
    assert '"chunks": []' in llm.results[0][0]["content"]
    assert "made-up" not in out["reply"]
    assert any(e["action"] == "kb_invalid_citation" for e in h.service.audit.entries())
```

- [ ] **Step 2:** FAIL. **Step 3:** implement. System prompt rule (Georgian, in `SYSTEM`): for questions about hold, timers, photo check or consumer rights, call `answer_question`, answer only from returned chunks, cite each claim `[kb:id]`, and if `chunks` is empty say it is not in the sources and point to the human console; never give legal advice. Event `{"type": "citations", "ids": [...]}` appended to `s.events` when valid markers exist. `GET /api/kb/{chunk_id}` returns `{chunk_id, title, text_ka, summary_en, source_url, checked_at, verified}` or 404.
- [ ] **Step 4:** PASS; full `uv run pytest -q` and `uv run ruff check .`. **Step 5:** commit `AI-35: answer_question tool with citation post-check`.

### Task 4: Citation chip (frontend)

**Files:** Create `frontend/src/features/chat/citations.ts`, `citations.test.ts`, `citation-chip.tsx`; Modify `frontend/src/api/schemas.ts`, `endpoints.ts`, `hooks.ts`, `fixtures.ts`, `features/chat/chat-panel.tsx`, `i18n/ka.ts`, `i18n/en.ts`

- [ ] **Step 1: Failing test**

```ts
import { describe, expect, it } from "vitest";
import { splitCitations } from "./citations";

describe("splitCitations", () => {
  it("splits text and markers", () => {
    expect(splitCitations("ბლოკი [kb:tbc-hold-what] და")).toEqual([
      { kind: "text", value: "ბლოკი " },
      { kind: "cite", id: "tbc-hold-what" },
      { kind: "text", value: " და" },
    ]);
  });
  it("ignores malformed markers and returns plain text", () => {
    expect(splitCitations("x [kb:Bad Id] y")).toEqual([{ kind: "text", value: "x [kb:Bad Id] y" }]);
  });
});
```

- [ ] **Step 2:** `cd frontend && npx vitest run src/features/chat/citations.test.ts` -> FAIL. **Step 3:** implement with `/\[kb:([a-z0-9-]{3,60})\]/g`. `KbChunk` Zod (`source_url: z.string().url()`), `api.kbChunk` modeled on `bundle` in `endpoints.ts`, `useKbChunk(id, enabled)`. `CitationChip`: shadcn `Badge` as a button opening a `Dialog` with the title, `<Ka>` text, English summary via `<T>` when locale is `en`, a "not yet verified" badge when `verified` is false, source as `<a rel="noreferrer noopener" target="_blank">` only when `safeHttpUrl(source_url)` (`lib/safe-url.ts`) is non-null. In `chat-panel.tsx` replace the single `<Ka as="p">{turn.text}</Ka>` with a `<p>` that maps parts to `<Ka>` spans and chips (still text nodes only). Add keys `chat.citation`, `chat.sourceTitle`, `chat.sourceOpen`, `chat.notVerified` to both dictionaries.
- [ ] **Step 4:** `npx vitest run`, `npm run build`, `npm run lint` pass. **Step 5:** commit `AI-35: citation chips in chat`.

## Acceptance criteria

- [ ] 20-question KB set recall@3 >= 0.9 (offline, trigram path); same set with the real embedder recorded when run.
- [ ] Answers cite valid ids or the tool returns no chunks and the agent declines; invalid markers never reach the UI.
- [ ] ka and en questions both answered; chip opens the chunk.

## Risks

- Legal text accuracy: shipping unverified consumer-law content is worse than shipping none. Keep `verified: false` visible until read against the primary source.
- English queries against Georgian chunks: covered by indexing `summary_en`; check the trigram-only English recall before relying on embeddings.
- The model may ignore the tool and answer from the old FAQ block. Remove FAQ lines the KB covers when `KB_ENABLED=true`, keep them otherwise.
- Demo reset creates an empty schema: re-run the KB upsert in `demo_reset` and at startup (same hook as AI-34).
- Owners: backend and `shopper.py` are Nika's area (coordinate); chat UI is Lazare's. `GET /api/kb/...` is a new API shape: Nika and Lazare agree before merge.
