"""Knowledge base with citations (AI-35): docs/kb/*.md -> chunks -> search.

Content: team-reviewed markdown in docs/kb (format in docs/kb/README.md). It is the only retrievable text: no
ingestion endpoint, no merchant or user text. Every topic has a Georgian and an English chunk
(`<topic>-ka`, `<topic>-en`); answers cite them as `[kb:<id>]`.

Search works with no database and no key: a lexical scorer (Georgian suffix stemming shared with the merchant
search, prefix / one-typo matching, title and keywords boosted) ranks topics, and the chunk in the requested
language is returned. When `configure(db, embedder)` was called, `search` also runs vector search over the
`kb_chunk` table and fuses it with the lexical ranking (RRF); any DB or embedding failure falls back to lexical.

Public API (the agent's answer_question tool uses `answer_context`):
- `load_kb(dir) -> list[KbChunk]`
- `search_lexical(query, k=3, lang=None) -> list[dict]`
- `async search(query, k=3, lang=None) -> list[dict]`  dict = {id, title, text, source, verified, lang}
- `async answer_context(query, lang=None, k=3) -> {ok, source: "kb", chunks, say?}`
- `validate_citations(reply, allowed) -> (clean_reply, valid_ids, invalid_ids)`
"""

from __future__ import annotations

import asyncio
import math
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from daraji_backend.merchants.core import _close, _norm, _stem
from daraji_backend.retrieval.embed import TABLE_DIMS, Embedder, vec_literal
from daraji_backend.retrieval.hybrid import VEC_MIN_SIM, rrf

KB_DIR = Path(__file__).resolve().parents[4] / "docs" / "kb"
Lang = Literal["ka", "en"]
MAX_BODY = 1200
MIN_SCORE = 1.0  # below this the question is off-topic: return nothing ("not in my sources")
CITE_RE = re.compile(r"\[kb:([a-z0-9-]{3,60})\]")
ANY_CITE_RE = re.compile(r"\s?\[kb:[^\]]*\]")
DECLINE_KA = "ეს ჩემს წყაროებში არ არის"
DECLINE_EN = "not in my sources"
DECLINES = (DECLINE_KA, DECLINE_EN)

_HEADING = re.compile(r"^## \[([a-z0-9-]{3,57})\] (ka|en) \| (.+)$")
_FRONT = re.compile(r"\A---\n(.*?)\n---\n", re.S)
_TOKEN = re.compile(r"\w+")
STOPWORDS = {
    # en
    "a", "an", "the", "is", "are", "am", "be", "was", "do", "does", "did", "i", "my", "me", "you", "your", "it",
    "what", "how", "when", "where", "who", "why", "which", "can", "could", "will", "would", "should", "if", "of",
    "to", "in", "on", "for", "and", "or", "not", "no", "with", "this", "that", "there", "get", "happens", "about",
    "daraji", "tell", "please", "long", "much", "many", "after", "before", "then", "so", "at", "by", "from",
    # ka
    "რა", "როგორ", "როდის", "სად", "ვინ", "რატომ", "რომელი", "არის", "იქნება", "მაქვს", "გაქვს", "აქვს", "ჩემი",
    "ჩემს", "შენი", "თუ", "და", "ან", "არ", "ვერ", "ეს", "ის", "ამ", "იმ", "მე", "შენ", "რომ", "კი", "უნდა",
    "შემიძლია", "შეიძლება", "ხდება", "მოხდება", "დარაჯი", "დარაჯის", "რამდენ", "რამდენი", "ხანში", "მერე",
    "შემდეგ", "მითხარი", "გთხოვ", "რაში", "რისი", "ჩემთვის", "მიერ",
}  # fmt: skip


@dataclass(frozen=True)
class KbChunk:
    chunk_id: str  # "<topic>-<lang>"
    topic: str
    doc_id: str
    lang: Lang
    title: str
    text: str
    keywords: str
    source: str
    verified: bool

    def public(self) -> dict:
        return {
            "id": self.chunk_id,
            "title": self.title,
            "text": self.text,
            "source": self.source,
            "verified": self.verified,
            "lang": self.lang,
        }

    @property
    def search_text(self) -> str:
        return f"{self.title}\n{self.keywords}\n{self.text}"


# --- loading ---------------------------------------------------------------------------------------------


def _front_matter(raw: str, path: Path) -> tuple[dict[str, str], str]:
    m = _FRONT.match(raw)
    if not m:
        raise ValueError(f"{path.name}: missing front matter")
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    for key in ("doc_id", "source", "verified"):
        if not meta.get(key):
            raise ValueError(f"{path.name}: front matter needs {key}")
    if meta["verified"] not in ("true", "false"):
        raise ValueError(f"{path.name}: verified must be true or false")
    return meta, raw[m.end() :]


def load_kb(kb_dir: Path = KB_DIR) -> list[KbChunk]:
    """Parse every docs/kb/*.md (README.md excluded). Raises ValueError on a malformed file."""
    chunks: list[KbChunk] = []
    for path in sorted(kb_dir.glob("*.md")):
        if path.name.lower() == "readme.md":
            continue
        meta, body = _front_matter(path.read_text(encoding="utf-8"), path)
        current: dict[str, Any] | None = None
        blocks: list[dict[str, Any]] = []
        for line in body.splitlines():
            h = _HEADING.match(line)
            if h:
                current = {"topic": h.group(1), "lang": h.group(2), "title": h.group(3).strip(), "lines": []}
                blocks.append(current)
            elif line.startswith("## "):
                raise ValueError(f"{path.name}: bad heading {line!r} (want '## [topic] ka|en | Title')")
            elif current is not None:
                current["lines"].append(line)
        for b in blocks:
            lines = [x for x in b["lines"] if x.strip()]
            keywords = ""
            if lines and lines[0].startswith("keywords:"):
                keywords = lines.pop(0).split(":", 1)[1].strip()
            text = "\n".join(lines).strip()
            if not text or len(text) > MAX_BODY:
                raise ValueError(f"{path.name}: [{b['topic']}] {b['lang']} body empty or over {MAX_BODY} chars")
            chunks.append(
                KbChunk(
                    chunk_id=f"{b['topic']}-{b['lang']}",
                    topic=b["topic"],
                    doc_id=meta["doc_id"],
                    lang=b["lang"],
                    title=b["title"],
                    text=text,
                    keywords=keywords,
                    source=meta["source"],
                    verified=meta["verified"] == "true",
                )
            )
    ids = [c.chunk_id for c in chunks]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate kb chunk ids")
    return chunks


# --- lexical search ----------------------------------------------------------------------------------------


def _stems(text: str) -> list[str]:
    out = []
    for w in _TOKEN.findall(_norm(text)):
        if w in STOPWORDS or (len(w) < 2 and not w.isdigit()):
            continue
        out.append(_stem(w))
    return out


def _hit(q: str, terms: set[str]) -> bool:
    if q in terms:
        return True
    if q.isdigit():
        return False
    return any(_close(q, t) for t in terms if not t.isdigit())


class LexicalIndex:
    """BM25-like scoring over stems; title and keywords count double. Topic score = best of its chunks."""

    def __init__(self, chunks: list[KbChunk]):
        self.chunks = chunks
        self.fields = [(set(_stems(c.title)) | set(_stems(c.keywords)), set(_stems(c.text))) for c in chunks]
        n = len(chunks)
        vocab: dict[str, int] = {}
        for strong, body in self.fields:
            for t in strong | body:
                vocab[t] = vocab.get(t, 0) + 1
        self.n, self.df = n, vocab

    def _idf(self, q: str) -> float:
        df = self.df.get(q)
        if df is None:  # fuzzy match: use the rarest close term
            close = [self.df[t] for t in self.df if _close(q, t)] if not q.isdigit() else []
            df = min(close) if close else self.n
        return math.log(1 + (self.n - df + 0.5) / (df + 0.5))

    def score_topics(self, query: str) -> list[tuple[str, float]]:
        qs = list(dict.fromkeys(_stems(query)))
        best: dict[str, float] = {}
        for c, (strong, body) in zip(self.chunks, self.fields, strict=True):
            s = 0.0
            for q in qs:
                if _hit(q, strong):
                    s += 2.0 * self._idf(q)
                elif _hit(q, body):
                    s += 1.0 * self._idf(q)
            if s > best.get(c.topic, 0.0):
                best[c.topic] = s
        order = {c.topic: i for i, c in enumerate(self.chunks)}
        return sorted(((t, s) for t, s in best.items() if s >= MIN_SCORE), key=lambda x: (-x[1], order[x[0]]))


def detect_lang(text: str) -> Lang:
    return "ka" if re.search(r"[Ⴀ-ჿᲐ-Ჿ]", text) else "en"


class KnowledgeBase:
    def __init__(
        self,
        chunks: list[KbChunk],
        db: Any = None,
        embedder: Embedder | None = None,
        lexical: LexicalIndex | None = None,
    ):
        self.chunks = chunks
        self.by_id = {c.chunk_id: c for c in chunks}
        self.by_topic: dict[str, dict[str, KbChunk]] = {}
        for c in chunks:
            self.by_topic.setdefault(c.topic, {})[c.lang] = c
        self.lexical = lexical if lexical is not None and lexical.chunks == chunks else LexicalIndex(chunks)
        self.db, self.embedder = db, embedder
        self.timeout_s = 3.0

    def _pick(self, topics: list[str], k: int, lang: str | None, query: str) -> list[dict]:
        want = lang if lang in ("ka", "en") else detect_lang(query)
        out = []
        for t in topics[:k]:
            versions = self.by_topic.get(t, {})
            c = versions.get(want) or next(iter(versions.values()), None)
            if c:
                out.append(c.public())
        return out

    def search_lexical(self, query: str, k: int = 3, lang: str | None = None) -> list[dict]:
        return self._pick([t for t, _ in self.lexical.score_topics(query)], k, lang, query)

    async def _vector_topics(self, query: str) -> list[str]:
        vec = (await asyncio.wait_for(self.embedder.embed([query], "query"), self.timeout_s))[0]
        with self.db.lock:
            rows = self.db.conn.execute(
                "SELECT chunk_id FROM kb_chunk WHERE embedding IS NOT NULL AND embedding_model = %(model)s"
                " AND 1 - (embedding OPERATOR(extensions.<=>) %(qv)s::extensions.halfvec) >= %(min_sim)s"
                " ORDER BY embedding OPERATOR(extensions.<=>) %(qv)s::extensions.halfvec LIMIT 20",
                {"model": self.embedder.model, "qv": vec_literal(vec), "min_sim": VEC_MIN_SIM},
            ).fetchall()
        topics = [self.by_id[r[0]].topic for r in rows if r[0] in self.by_id]
        return list(dict.fromkeys(topics))

    async def search(self, query: str, k: int = 3, lang: str | None = None) -> list[dict]:
        lexical = [t for t, _ in self.lexical.score_topics(query)]
        if self.db is None or self.embedder is None or not query.strip():
            return self._pick(lexical, k, lang, query)
        try:
            vector = await self._vector_topics(query)
        except Exception as exc:  # DB or embedding outage: lexical answer, audited
            audit = getattr(self.db, "audit", None)
            if audit is not None:
                try:
                    audit.append(None, "retrieval", "fallback", {"index": "kb_chunk", "reason": type(exc).__name__})
                except Exception:
                    pass
            return self._pick(lexical, k, lang, query)
        fused = rrf([[("kb", t) for t in lexical], [("kb", t) for t in vector]])
        return self._pick([t for _, t in fused], k, lang, query)


@lru_cache(maxsize=1)
def _default_chunks() -> tuple[KbChunk, ...]:
    return tuple(load_kb(KB_DIR))


_state: dict[str, Any] = {"db": None, "embedder": None}


@lru_cache(maxsize=1)
def _default_lexical() -> LexicalIndex:
    return LexicalIndex(list(_default_chunks()))


def default_kb() -> KnowledgeBase:
    """The docs/kb knowledge base; the lexical index is built once per process, not once per question."""
    return KnowledgeBase(list(_default_chunks()), _state["db"], _state["embedder"], _default_lexical())


def configure(db: Any = None, embedder: Embedder | None = None) -> None:
    """Turn on hybrid KB search (call with the orchestrator's DB and embedder); configure() turns it off."""
    _state["db"], _state["embedder"] = db, embedder


def search_lexical(query: str, k: int = 3, lang: str | None = None) -> list[dict]:
    return default_kb().search_lexical(query, k, lang)


async def search(query: str, k: int = 3, lang: str | None = None) -> list[dict]:
    """Top-k chunks [{id, title, text, source, verified, lang}]; [] when nothing is relevant."""
    return await default_kb().search(query, k, lang)


async def answer_context(query: str, lang: str | None = None, k: int = 3) -> dict:
    """Payload for the answer_question tool. Empty chunks -> `say` holds the agreed decline sentence."""
    chunks = await search(query, k, lang)
    out: dict[str, Any] = {"ok": True, "source": "kb", "chunks": chunks}
    if not chunks:
        want = lang if lang in ("ka", "en") else detect_lang(query)  # the same rule _pick uses for chunks
        out["say"] = DECLINE_KA if want == "ka" else DECLINE_EN
    elif any(not c["verified"] for c in chunks):
        out["note"] = "verified=false chunks are not checked against the primary source: say so, no legal advice"
    return out


def validate_citations(reply: str, allowed: set[str]) -> tuple[str, list[str], list[str]]:
    """Strip [kb:...] markers not in `allowed` (retrieved this turn). Returns (clean reply, valid, invalid)."""
    valid, invalid = [], []

    def repl(m: re.Match) -> str:
        cid = CITE_RE.fullmatch(m.group(0).strip())
        if cid and cid.group(1) in allowed:
            valid.append(cid.group(1))
            return m.group(0)
        invalid.append(cid.group(1) if cid else m.group(0).strip()[4:-1])
        return ""

    clean = ANY_CITE_RE.sub(repl, reply)
    return clean, list(dict.fromkeys(valid)), list(dict.fromkeys(invalid))


# --- kb_chunk table (hybrid) ---------------------------------------------------------------------------------

UPSERT_KB = (
    "INSERT INTO kb_chunk (chunk_id, doc_id, lang, title, body, source, verified, search_text, embedding,"
    " embedding_model, dims, indexed_at) VALUES (%(chunk_id)s, %(doc_id)s, %(lang)s, %(title)s, %(body)s,"
    " %(source)s, %(verified)s, %(search_text)s, %(embedding)s::extensions.halfvec, %(embedding_model)s, %(dims)s,"
    " now()) ON CONFLICT (chunk_id) DO UPDATE SET doc_id = excluded.doc_id, lang = excluded.lang,"
    " title = excluded.title, body = excluded.body, source = excluded.source, verified = excluded.verified,"
    " search_text = excluded.search_text, embedding = excluded.embedding,"
    " embedding_model = excluded.embedding_model, dims = excluded.dims, indexed_at = now()"
)


async def reindex_kb(db: Any, embedder: Embedder | None, chunks: list[KbChunk] | None = None) -> int:
    """Upsert every chunk into kb_chunk (vectors when an embedder works), drop chunks no longer in docs/kb."""
    from daraji_backend.retrieval.index import _vectors

    chunks = list(_default_chunks()) if chunks is None else chunks
    vecs = await _vectors(embedder, [c.search_text for c in chunks], getattr(db, "audit", None), "kb_chunk")
    with db.transaction():
        for c, v in zip(chunks, vecs, strict=True):
            db.conn.execute(
                UPSERT_KB,
                {
                    "chunk_id": c.chunk_id,
                    "doc_id": c.doc_id,
                    "lang": c.lang,
                    "title": c.title,
                    "body": c.text,
                    "source": c.source,
                    "verified": c.verified,
                    "search_text": c.search_text,
                    "embedding": v,
                    "embedding_model": embedder.model if v else None,
                    "dims": TABLE_DIMS if v else None,
                },
            )
        db.conn.execute("DELETE FROM kb_chunk WHERE NOT (chunk_id = ANY(%s))", ([c.chunk_id for c in chunks],))
    return len(chunks)
