"""AI-35: validate docs/kb and (optionally) rebuild the retrieval tables.

    cd backend && uv run python -m scripts.build_kb              # parse + validate docs/kb, print chunk list
    cd backend && uv run python -m scripts.build_kb --db         # also rebuild kb_chunk + product_index in DB_SCHEMA

With --db, vectors are written only when a Gemini key is configured (LLM_PROVIDER=gemini, LLM_API_KEY); otherwise
rows get no embedding and search runs lexical / trigram. Exit code 1 on a malformed KB file.
"""

from __future__ import annotations

import argparse
import asyncio
import sys


def main() -> int:
    from daraji_backend.retrieval.kb import KB_DIR, load_kb

    ap = argparse.ArgumentParser(description="Validate docs/kb and optionally rebuild retrieval tables")
    ap.add_argument("--db", action="store_true", help="rebuild kb_chunk and product_index in DB_SCHEMA")
    args = ap.parse_args()
    try:
        chunks = load_kb(KB_DIR)
    except ValueError as exc:
        print(f"KB invalid: {exc}", file=sys.stderr)
        return 1
    topics = {c.topic for c in chunks}
    missing = sorted(t for t in topics if {c.lang for c in chunks if c.topic == t} != {"ka", "en"})
    for c in chunks:
        print(f"{c.chunk_id:32} {c.lang} verified={str(c.verified).lower():5} {c.title}")
    print(f"{len(chunks)} chunks, {len(topics)} topics" + (f"; topics without ka+en: {missing}" if missing else ""))
    if missing:
        return 1
    if args.db:
        from daraji_backend.config import settings
        from daraji_backend.orchestrator.db import DB
        from daraji_backend.retrieval.embed import make_embedder
        from daraji_backend.retrieval.index import rebuild_indexes

        db = DB(settings.DATABASE_URL, settings.DB_SCHEMA)
        try:
            out = asyncio.run(rebuild_indexes(db, make_embedder(settings)))
        finally:
            db.close()
        print(f"rebuilt: {out}")
        return 1 if out["errors"] else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
