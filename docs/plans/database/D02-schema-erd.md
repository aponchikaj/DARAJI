# D02 Schema reference + ERD Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One page (`docs/DATABASE.md`) that shows every table, key, check and the reasons behind them, with an ER diagram that renders on GitHub, matching what the migrations really create.

**Architecture:** Documentation only, written after D03-D07 so it describes the final schema. The diagram is Mermaid `erDiagram` (GitHub renders it inline). A test keeps the documented table list honest.

**Tech Stack:** Markdown, Mermaid, pytest.

**Spec:** `docs/plans/database/README.md` (sections 1-3); ClickUp D02 (its first draft proposed 13 tables; the code Nika shipped keeps models as JSONB in 4 tables, which is simpler and already tested, so this page documents that design and why).

## Global Constraints

- The page describes the code, not wishes: every table, column and constraint named here must exist after `supabase db reset`.
- English (code and docs language rule in `CLAUDE.md`).

---

### Task 1: Write `docs/DATABASE.md`

**Files:**
- Create: `docs/DATABASE.md`

- [ ] **Step 1: Write the page with this content**

````markdown
# DARAJI database

PostgreSQL 17 on Supabase. Local: `supabase start`. Hosted: session pooler (port 5432).
Schema is owned by `supabase/migrations/`; the backend calls `daraji_admin.install_schema('<schema>')` at startup.

## Schemas

| Schema | What | Exposed by Supabase API |
| --- | --- | --- |
| `daraji` | live app data (`DB_SCHEMA`) | no |
| `daraji_r<timestamp>` | one per demo reset; old ones keep their data and audit chain | no |
| `daraji_admin` | step registry + installer + `order_transitions` | no |
| `public` | empty on purpose | yes (Supabase default) |

## Diagram

```mermaid
erDiagram
    mandates ||--o{ orders : "has"
    orders ||--o{ photos : "has"
    orders ||--o{ audit_log : "logged in (order_id, no FK)"
    mandates {
        text mandate_id PK "MND-1001..."
        text status "draft | active | closed"
        jsonb data "OpenMandate (contracts.py)"
        timestamptz created_at
        timestamptz updated_at
    }
    orders {
        text order_id PK "ORD-1001..."
        text mandate_id FK
        text state "12 OrderState values"
        text pay_id UK "TBC payId"
        jsonb data "Order (contracts.py)"
        timestamptz created_at
        timestamptz updated_at
    }
    photos {
        bigint photo_id PK "identity"
        text order_id FK
        text sha256 "duplicate-photo check"
        text path
        timestamptz created_at
    }
    audit_log {
        bigint seq PK "identity"
        text ts "hashed as text"
        text order_id "nullable"
        text actor
        text action
        text detail "canonical JSON, hashed as text"
        text prev_hash
        text hash UK
    }
```

## Rules the database enforces

| Rule | How | Migration step |
| --- | --- | --- |
| JSONB copy equals the lookup columns | `mandates_data_matches`, `orders_data_matches` checks | 10 |
| Only the 12 known order states | `orders.state` CHECK | 10 |
| One TBC payment per `pay_id` (callback idempotency) | `orders.pay_id` UNIQUE | 10 |
| Audit is append-only | triggers `audit_no_update`, `audit_no_truncate` | 20 |
| Audit rows chain (`prev_hash` = newest `hash`) | trigger `audit_chain_link` | 25 |
| Only allowed state transitions (`state.TRANSITIONS`) | trigger `orders_transition` + `daraji_admin.order_transitions` | 30 |
| P10: one active payment per mandate | partial unique index `orders_one_active_payment` | 30 |
| One open checkout per mandate (AP2) | partial unique index `orders_one_open_checkout` | 30 |
| `total > 0`, `confirmed_amount <= total` | `orders_amounts_valid` | 30 |
| No access for the public API roles | RLS on (no policies), grants revoked from `anon`, `authenticated` | 40 |

## Design decisions

- **Models as JSONB, lookups as columns.** `Order` has ~30 nested fields that change during the hackathon; storing the pydantic model as JSONB means no migration per field. Columns exist only for what queries filter on (`state`, `pay_id`, `mandate_id`), and checks keep them equal to the JSONB.
- **Audit `ts` and `detail` are text.** The SHA-256 chain is computed over these exact strings; a `timestamptz`/`jsonb` round trip could change the bytes and break verification.
- **Hash computed in Python, chain checked in both places.** Python computes it under an advisory lock; Postgres refuses rows whose `prev_hash` does not link.
- **Schema per demo reset.** Reset never deletes audit history; the new chain's first row records the old chain's last hash.
- **Photos.** Files on the backend disk (`PHOTO_DIR`), sha256 + path in `photos` (Storage is optional, D06).
- **Catalogs and price history** are mock JSON files, not tables (README: real vs mocked).
````

- [ ] **Step 2:** Open it in the GitHub preview (push the branch, open the file) and check the diagram renders.

### Task 2: Keep the page honest

**Files:**
- Test: `backend/tests/test_schema_install.py` (append)

- [ ] **Step 1: Write the test**

```python
def test_database_doc_lists_the_real_tables(pg_schema):
    from pathlib import Path

    doc = (Path(__file__).resolve().parents[2] / "docs" / "DATABASE.md").read_text(encoding="utf-8")
    url, schema = pg_schema
    d = DB(url, schema)
    for table in tables(d.conn, schema):
        assert f"    {table} {{" in doc, f"{table} missing from the ERD in docs/DATABASE.md"
    d.close()
```

- [ ] **Step 2: Run** `cd backend && uv run pytest tests/test_schema_install.py::test_database_doc_lists_the_real_tables -v` -> PASS.
- [ ] **Step 3: Commit**

```bash
git add docs/DATABASE.md backend/tests/test_schema_install.py
git -c commit.gpgsign=false commit -m "Docs: database reference with ERD and enforced rules"
```

- [ ] **Step 4:** Paste the diagram link into ClickUp D02 -> `done`.

## Self-review

- ClickUp D02's 13-table proposal is consciously replaced by the shipped 4-table JSONB design; the reasons are on the page, so judges and Nika see it was a decision.
- Every rule row points at a migration step that exists in D03/D04/D05/D07.
