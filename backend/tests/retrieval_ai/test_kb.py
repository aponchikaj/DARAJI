"""AI-35: knowledge base loader, offline lexical search (20 ka+en questions), citations, hybrid KB over Postgres."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from daraji_backend.orchestrator.db import DB
from daraji_backend.retrieval import kb
from daraji_backend.retrieval.kb import KB_DIR, KnowledgeBase, load_kb, reindex_kb, validate_citations
from tests.retrieval_ai.fake_embedder import DownEmbedder, FakeEmbedder

GOLDEN = json.loads((Path(__file__).parent / "kb_golden.json").read_text(encoding="utf-8"))
REQUIRED_TOPICS = {
    "hold-what", "hold-capture", "timers-auto-capture", "timers-no-delivery", "photo-check-how",
    "rights-return", "human-review-when", "cashback-check", "mandate-chain",
}  # fmt: skip


def _topic(hit: dict) -> str:
    return hit["id"].rsplit("-", 1)[0]


def _recall(hits: list[dict], expected: list[str]) -> float:
    return len({_topic(h) for h in hits[:3]} & set(expected)) / min(len(expected), 3)


def test_every_topic_is_bilingual_short_and_sourced():
    chunks = load_kb(KB_DIR)
    assert REQUIRED_TOPICS <= {c.topic for c in chunks}
    for topic in {c.topic for c in chunks}:
        assert {c.lang for c in chunks if c.topic == topic} == {"ka", "en"}, topic
    for c in chunks:
        assert c.chunk_id == f"{c.topic}-{c.lang}" and c.source and len(c.text) <= kb.MAX_BODY
        if c.lang == "ka":
            assert any("ა" <= ch <= "ჰ" for ch in c.text), c.chunk_id


def test_verified_flag_comes_from_front_matter():
    by_doc = {c.doc_id: c.verified for c in load_kb(KB_DIR)}
    assert by_doc["tbc-hold"] is True
    assert by_doc["consumer-rights"] is False  # until a human reads the law on matsne.gov.ge
    rights = next(c for c in load_kb(KB_DIR) if c.chunk_id == "rights-return-en")
    assert "matsne.gov.ge" in rights.source


def test_malformed_file_raises(tmp_path):
    (tmp_path / "x.md").write_text("---\ndoc_id: x\nsource: s\nverified: maybe\n---\n", encoding="utf-8")
    with pytest.raises(ValueError, match="verified"):
        load_kb(tmp_path)
    (tmp_path / "x.md").write_text("---\ndoc_id: x\nsource: s\nverified: true\n---\n## bad\n", encoding="utf-8")
    with pytest.raises(ValueError, match="heading"):
        load_kb(tmp_path)


def test_golden_set_is_20_questions_ka_and_en():
    langs = [q["lang"] for q in GOLDEN["queries"]]
    assert len(langs) == 20 and langs.count("ka") == 10 and langs.count("en") == 10


async def test_lexical_recall_at_3_offline():
    scores, misses = [], []
    for case in GOLDEN["queries"]:
        hits = await kb.search(case["q"], k=3, lang=case["lang"])
        assert all(h["lang"] == case["lang"] for h in hits), case["q"]
        r = _recall(hits, case["expected"])
        scores.append(r)
        if r < 1:
            misses.append((case["q"], [h["id"] for h in hits]))
    recall = sum(scores) / len(scores)
    assert recall >= 0.9, f"recall@3={recall:.3f}; misses: {misses}"


@pytest.mark.parametrize("case", GOLDEN["off_topic"], ids=lambda c: c["q"])
async def test_off_topic_returns_nothing_and_declines(case):
    assert await kb.search(case["q"], lang=case["lang"]) == []
    ctx = await kb.answer_context(case["q"], lang=case["lang"])
    assert ctx["ok"] and ctx["source"] == "kb" and ctx["chunks"] == []
    assert ctx["say"] == (kb.DECLINE_KA if case["lang"] == "ka" else kb.DECLINE_EN)


async def test_answer_context_shape_and_language_choice():
    ctx = await kb.answer_context("where is my money", lang="ka")  # English question, Georgian UI
    assert ctx["chunks"][0]["id"] == "hold-what-ka"
    assert set(ctx["chunks"][0]) == {"id", "title", "text", "source", "verified", "lang"}
    assert "say" not in ctx
    rights = await kb.answer_context("can I return the item by law")
    assert rights["chunks"][0]["verified"] is False and "note" in rights


def test_validate_citations_strips_unknown_and_malformed():
    reply = "ბლოკი იხსნება [kb:timers-no-delivery-ka] [kb:made-up] [kb:Bad Id]"
    clean, ok, bad = validate_citations(reply, {"timers-no-delivery-ka"})
    assert ok == ["timers-no-delivery-ka"] and bad == ["made-up", "Bad Id"]
    assert clean == "ბლოკი იხსნება [kb:timers-no-delivery-ka]"


@pytest.fixture
def db(pg_schema):
    d = DB(*pg_schema)
    yield d
    d.close()


async def test_reindex_kb_and_hybrid_search(db):
    emb = FakeEmbedder()
    chunks = load_kb(KB_DIR)
    assert await reindex_kb(db, emb, chunks) == len(chunks)
    assert await reindex_kb(db, emb, chunks[:-1]) == len(chunks) - 1  # stale chunk deleted
    n, with_vec = db.conn.execute("SELECT count(*), count(embedding) FROM kb_chunk").fetchone()
    assert n == with_vec == len(chunks) - 1
    hybrid = KnowledgeBase(chunks, db, emb)
    hits = await hybrid.search("how long is the hold if nothing arrives", lang="en")
    assert _topic(hits[0]) == "timers-no-delivery"
    assert await hybrid.search("what is the weather in Paris", lang="en") == []  # vector floor keeps it empty


async def test_hybrid_kb_falls_back_to_lexical_and_audits(db):
    chunks = load_kb(KB_DIR)
    await reindex_kb(db, None, chunks)  # no embedder: rows without vectors
    assert db.conn.execute("SELECT count(embedding) FROM kb_chunk").fetchone()[0] == 0
    down = KnowledgeBase(chunks, db, DownEmbedder())
    lexical = KnowledgeBase(chunks).search_lexical("სად არის ჩემი ფული?", lang="ka")
    assert await down.search("სად არის ჩემი ფული?", lang="ka") == lexical
    assert any(e["actor"] == "retrieval" and e["action"] == "fallback" for e in db.audit.entries())
