# AI-74 API reference for the AI endpoints Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `/docs` groups every route under a tag with a one-line summary, and the API map in `docs/plans/frontend/README.md` lists every route including the AI ones.

**Architecture:** Routes in `create_app` (`backend/src/daraji_backend/orchestrator/app.py`) are untagged, so Swagger shows one flat "default" list. Add `tags=[...]` and `summary=...` to each decorator and `openapi_tags` metadata to `FastAPI(...)`. Tags: `agent` (chat, steps, history, compare, product detail, research), `mandates`, `orders`, `audit`, `llm` (usage, cost), `admin` (kill switch), `demo`, `payments` (TBC callback), `ui` (`/`, `/ui/return`), `health`. Response models are added only where a pydantic model already exists (`MandateTerms` for mandates); everything else stays a plain dict (YAGNI; the frontend Zod schemas are the contract). The docs table is `docs/plans/frontend/README.md` section 2.

**Tech Stack:** FastAPI OpenAPI metadata, pytest reading `app.openapi()`, markdown.

**Spec:** tasks.json AI-74. Do this last in E7 so the table is final.

## Global Constraints

- Documentation and metadata only: no route paths, bodies or status codes change. Existing tests must pass untouched.
- Summaries in English (developer docs); user-facing Georgian error texts stay unchanged.
- The table in the frontend README must list every route in `app.py`; a test enforces that the OpenAPI paths and the README rows agree (cheap drift guard).
- No secrets, no internal hostnames in the docs.

## Files

- Modify: `backend/src/daraji_backend/orchestrator/app.py`
- Create: `backend/tests/test_openapi_tags.py`
- Modify: `docs/plans/frontend/README.md` (section 2), `docs/plans/ai/A07-api-and-backend.md` (status column)

## Interfaces

- Produces: `OPENAPI_TAGS` list in `app.py`; every operation has `tags` and `summary`.

---

### Task 1: Failing test

- [ ] **Step 1: `backend/tests/test_openapi_tags.py`**

```python
"""AI-74: every route has a tag and a summary, and the frontend API map lists every route."""

from __future__ import annotations

import re
from pathlib import Path

README = Path(__file__).resolve().parents[2] / "docs" / "plans" / "frontend" / "README.md"
HIDDEN = {"/", "/ui/return"}  # browser pages, documented in prose


def operations(h):
    spec = h.orch_app.openapi()
    for path, item in spec["paths"].items():
        for method, op in item.items():
            yield method.upper(), path, op


async def test_every_operation_has_tag_and_summary(h):
    missing = [f"{m} {p}" for m, p, op in operations(h) if not op.get("tags") or not op.get("summary")]
    assert not missing, missing


async def test_tags_are_the_documented_set(h):
    spec = h.orch_app.openapi()
    declared = {t["name"] for t in spec["tags"]}
    used = {t for _, _, op in operations(h) for t in op.get("tags", [])}
    assert used <= declared and {"agent", "orders", "llm", "admin", "demo"} <= used


def normalize(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "{}", path)


async def test_frontend_api_map_lists_every_route(h):
    text = README.read_text(encoding="utf-8")
    documented = {normalize(m) for m in re.findall(r"`(?:GET|POST)\s+(/(?:api|payments)[^`\s?]*)", text)}
    actual = {normalize(p) for _, p, _ in operations(h) if p not in HIDDEN}
    assert actual <= documented, sorted(actual - documented)
```

- [ ] **Step 2:** `cd backend && uv run pytest -q tests/test_openapi_tags.py 2>&1 | tail -n 15` -> FAIL (no tags; routes missing in the table).

### Task 2: Tags and summaries

- [ ] **Step 1: `app.py`** above `create_app`:

```python
OPENAPI_TAGS = [
    {"name": "health", "description": "Liveness, LLM status, audit chain"},
    {"name": "agent", "description": "Chat with the Shopper, live steps, history, product comparison and research"},
    {"name": "mandates", "description": "Open mandates (AP2): draft, sign"},
    {"name": "orders", "description": "Orders, approval, payment refresh, photos, offers, human console, bundle"},
    {"name": "audit", "description": "Append-only hash-chained audit log"},
    {"name": "llm", "description": "LLM usage and cost (estimates)"},
    {"name": "admin", "description": "Operator controls: kill switch (X-Admin-Token when configured)"},
    {"name": "demo", "description": "Demo buttons: reset, deliver, fast-forward (X-Admin-Token when configured)"},
    {"name": "payments", "description": "TBC callback"},
    {"name": "ui", "description": "Browser pages"},
]
```

`app = FastAPI(title="DARAJI orchestrator", lifespan=lifespan, openapi_tags=OPENAPI_TAGS)`. Then on each decorator add `tags=[...], summary="..."` using a table (path -> tag, summary):

| Route | Tag | Summary |
| --- | --- | --- |
| `GET /` | ui | Fallback page |
| `GET /ui/return` | ui | TBC return redirect to the frontend |
| `GET /api/health` | health | Health, payment mode, LLM status |
| `POST /api/chat` | agent | Send a message to the Shopper |
| `GET /api/chat/{id}/steps` | agent | Live agent steps |
| `GET /api/chat/{id}` | agent | Chat history |
| `POST /api/chat/{id}/reset` | agent | Reset a chat session |
| `GET /api/products/compare` | agent | Compare both merchants (claimed vs real discount) |
| `GET /api/products/research` | agent | Research a chosen product across shops |
| `GET /api/products/{m}/{p}`, `.../promo/{id}` | agent | Typed product and promo detail |
| `GET/POST /api/mandates...` | mandates | Get, create, confirm a mandate |
| `POST /api/purchase` | orders | Buy without the LLM |
| `/api/orders...` | orders | list, get, approve, deny, refresh, confirm-ok, photos, offer, human, bundle, inspection, cost |
| `GET /api/audit` | audit | Audit entries and chain check |
| `GET /api/llm/usage`, `GET /api/chat/{id}/cost` | llm | LLM usage, session cost |
| `POST /api/admin/payments` | admin | Payments kill switch |
| `/api/demo/...` | demo | Reset, deliver, fast-forward |
| `POST /payments/tbc/callback` | payments | TBC callback (re-reads status with GET) |

- [ ] **Step 2: `docs/plans/frontend/README.md` section 2.** Add a row per new route using the same column layout (`GET /api/chat/{session}` etc.), written with a backtick before the method so the regex above matches (`` `GET /api/llm/usage` ``). Update the `Health` row text to "(payment_mode, llm, llm_status, admin_open, audit_chain_ok)". Add a sentence: "Interactive reference: `http://localhost:8000/docs`, grouped by tag."
- [ ] **Step 3:** `uv run pytest -q tests/test_openapi_tags.py` -> PASS; full suite; `uv run ruff check .`. In the browser open `http://localhost:8000/docs`: sections are grouped. Commit `git -c commit.gpgsign=false commit -m "Docs: OpenAPI tags and API map for the AI endpoints (AI-74)"`.

## Acceptance

- `/docs` groups routes by tag; every operation has a summary; the README table lists every route (test-enforced).

## Risks

- The table-vs-routes test reads a docs file outside `backend/`: it skips when the file is absent (CI checkouts of `backend/` only): add `pytest.skip` if `README` does not exist.
- Routes added later by A08 (`/api/products/research`) must be added to the table in the same commit or the test fails: intended drift guard.

## Owner notes

Docs P1, 1 hour. Do it last; touching every decorator conflicts with other edits to `app.py`, so rebase just before.
