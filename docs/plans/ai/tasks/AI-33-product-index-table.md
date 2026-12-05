# AI-33 product_index table: pgvector halfvec + pg_trgm Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A private `product_index` table in the app schema that stores typed product text plus a 768-dim `halfvec` embedding and a trigram index, applied by `supabase db reset` through `daraji_admin.schema_steps`, locked down like every other table.

**Architecture:** Schema changes are SQL migrations that register DDL templates in `daraji_admin.schema_steps` (`supabase/migrations/20261205164149_daraji_admin_and_core.sql`: `insert into daraji_admin.schema_steps (step_no, name, ddl) values (N, 'name', $ddl$ ... $ddl$) on conflict (step_no) do nothing;`, template placeholder `%1$I` = target schema, literal percent written `%%`, finish with `select daraji_admin.upgrade_all();` as in `20261205171116_pin_function_search_path.sql`). The app only calls `daraji_admin.install_schema()` (`orchestrator/pg.py:install_schema`, called from `AuditLog.ensure_schema` and `DB`). Existing steps use numbers 10, 20, 25, 30, 40, 50, 60 and 70 (`20261205190000_llm_calls.sql`, AI-49, added while these plans were written); this task takes **110** (sibling plans claim 80 twice, AI-20 `chat_sessions` and AI-59 `photos_phash`, so the retrieval track uses the 110s: AI-33 110, AI-35 120, AI-48 130; step order only matters for dependencies and none exist between these). Re-check with `rg -n "^\([0-9]+," supabase/migrations` right before writing the file and take the next free multiple of 10 and update the three plans together. Extensions are global, so they are created at the top level of the migration file (outside the `$ddl$` template), in Supabase's `extensions` schema. Because `orchestrator/pg.py:use_schema` sets `search_path` to the app schema only, every pgvector and pg_trgm operator or function used later (AI-34) must be schema-qualified (`OPERATOR(extensions.<=>)`, `extensions.similarity(...)`); the DDL here qualifies the types and operator classes the same way.

**Tech Stack:** Postgres on Supabase (pgvector `halfvec`, `pg_trgm`), psycopg 3, pytest with the `pg_schema` fixture (`backend/tests/conftest.py`).

**Spec:** `TASKS.md` AI-33; `02-rag-and-retrieval.md` section 3. Depends on AI-32 (model and dims decision). This plan assumes 768 dims (`gemini-embedding-001`); if AI-32 picks a 1024-dim model, change `halfvec(768)` and the check constraint, nothing else.

## Global Constraints

- Schema only via `supabase/migrations/*.sql` registered in `daraji_admin.schema_steps`. No DDL in app code. File name sorts after `20261205171116`: use `20261206090000_product_index.sql`.
- RLS on, no policies, nothing granted to `anon`/`authenticated`. The lockdown step (40) only covers tables that existed then, so the new step repeats `enable row level security` and the `revoke` block for its own table.
- Merchant `description` and promo prose never enter the index: no such column, and `search_text` is built from typed fields only (`name`, `category`, `color`, `model`, `tags`).
- `contracts.py` untouched. If a SQL function is ever added, pin its `search_path` (step 60 pattern); this task adds none.
- Idempotent: `create ... if not exists`; `supabase db reset` and `install_schema` run twice both succeed.

## Interfaces

- Produces table `<schema>.product_index(merchant_id text, product_id text, name text, category text, color text, model text, price numeric(10,2), search_text text, embedding extensions.halfvec(768), embedding_model text, dims int, indexed_at timestamptz)`, primary key `(merchant_id, product_id)`; GIN trigram index `product_index_trgm` on `search_text`.
- Consumed by AI-34 (`retrieval/index.py`, `retrieval/hybrid.py`).

---

### Task 1: Verify the platform (no code)

- [ ] **Step 1:** `supabase start`, then in psql on :54322 run `select name, default_version from pg_available_extensions where name in ('vector','pg_trgm');` and `select nspname from pg_namespace where nspname = 'extensions';`. Expect both extensions and the `extensions` schema. `halfvec` needs pgvector 0.7 or newer (check `default_version`). If `vector` is missing or older, stop and escalate: the whole retrieval track depends on it; do not add a vector-less fallback table.

### Task 2: Failing schema test

**Files:** Create `backend/tests/test_product_index_schema.py`; Modify `backend/tests/test_schema_install.py` (constant `TABLES`, which now also contains `llm_calls`), `backend/tests/test_db_security.py` (constant `APP_TABLES`)

- [ ] **Step 1:** Add `"product_index"` to both constants (they assert the exact table set), and write:

```python
import psycopg
import pytest
from psycopg import sql

from daraji_backend.orchestrator.db import DB


@pytest.fixture
def db(pg_schema):
    d = DB(*pg_schema)
    yield d
    d.close()


def test_product_index_has_no_free_text_column(db):
    rows = db.conn.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_schema=%s AND table_name='product_index'",
        (db.schema,),
    ).fetchall()
    cols = {r[0] for r in rows}
    assert {"merchant_id", "product_id", "search_text", "embedding", "embedding_model", "dims"} <= cols
    assert not cols & {"description", "text", "promo_text"}


def test_trigram_index_exists(db):
    idx = db.conn.execute(
        "SELECT indexdef FROM pg_indexes WHERE schemaname=%s AND indexname='product_index_trgm'", (db.schema,)
    ).fetchone()
    assert idx and "gin_trgm_ops" in idx[0]


def test_vector_roundtrip_and_dims_check(db):
    vec = "[" + ",".join(["0.1"] * 768) + "]"
    db.conn.execute(
        "INSERT INTO product_index (merchant_id, product_id, name, category, price, search_text, embedding,"
        " embedding_model, dims) VALUES ('merchant_a','A-101','x','headphones',1,'x',%s::extensions.halfvec,'m',768)",
        (vec,),
    )
    assert db.conn.execute("SELECT count(*) FROM product_index").fetchone()[0] == 1
    with pytest.raises(psycopg.errors.CheckViolation):
        db.conn.execute(
            "INSERT INTO product_index (merchant_id, product_id, name, category, price, search_text,"
            " embedding_model, dims) VALUES ('merchant_a','A-102','x','headphones',1,'x','m',512)"
        )


@pytest.mark.parametrize("role", ["anon", "authenticated"])
def test_api_roles_cannot_read_product_index(db, role):
    with db.conn.transaction():
        db.conn.execute(sql.SQL("SET LOCAL ROLE ") + sql.Identifier(role))
        query = sql.SQL("SELECT 1 FROM ") + sql.Identifier(db.schema) + sql.SQL(".product_index")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with db.conn.transaction():
                db.conn.execute(query)
```

- [ ] **Step 2:** `cd backend && uv run pytest tests/test_product_index_schema.py tests/test_schema_install.py tests/test_db_security.py -q` -> FAIL (relation does not exist).

### Task 3: Migration

**Files:** Create `supabase/migrations/20261206090000_product_index.sql`

- [ ] **Step 1:** Write the file:

```sql
-- AI-33: retrieval index for products. Typed fields only: merchant free text is never indexed.
create extension if not exists vector with schema extensions;
create extension if not exists pg_trgm with schema extensions;

insert into daraji_admin.schema_steps (step_no, name, ddl) values
(110, 'product_index', $ddl$
create table if not exists %1$I.product_index (
    merchant_id text not null,
    product_id text not null,
    name text not null,
    category text not null,
    color text,
    model text,
    price numeric(10,2) not null check (price >= 0),
    search_text text not null check (char_length(search_text) <= 400),
    embedding extensions.halfvec(768),
    embedding_model text not null,
    dims int not null check (dims = 768),
    indexed_at timestamptz not null default now(),
    primary key (merchant_id, product_id)
);
create index if not exists product_index_trgm on %1$I.product_index
    using gin (search_text extensions.gin_trgm_ops);
alter table %1$I.product_index enable row level security;
do $do$
begin
    if exists (select 1 from pg_roles where rolname = 'anon') then
        revoke all on %1$I.product_index from anon, authenticated;
    end if;
end
$do$;
$ddl$)
on conflict (step_no) do nothing;

select daraji_admin.upgrade_all();
```

No HNSW index: 10 to 200 rows use an exact scan (research doc section 3); add one only past about 10k rows.
- [ ] **Step 2:** `supabase db reset` (repo root) finishes without error. Re-run the Task 2 tests -> PASS. Then `uv run pytest tests/test_schema_install.py tests/test_db_hardening.py tests/test_db_guards.py tests/test_demo_reset_db.py -q`.
- [ ] **Step 3:** `install_schema` run twice returns 0 on the second call (`test_install_is_idempotent` already covers it; its `>= 2` first-call assertion stays true).
- [ ] **Step 4:** Commit `git -c commit.gpgsign=false commit -m "AI-33: product_index table (halfvec 768 + trigram), RLS, no API-role grants"`.

## Acceptance criteria

- [ ] `supabase db reset` applies the migration; DB tests green, including the updated table-set assertions.
- [ ] `anon` and `authenticated` get `InsufficientPrivilege` on `product_index`; RLS flag true.
- [ ] No column can hold merchant description text.

## Risks

- Hosted Supabase: `create extension ... with schema extensions` needs the migration role's privileges; `supabase db push` runs as `postgres`, which has them. Only the local image is verified by Task 1.
- Demo reset (`Daraji.demo_reset`, `orchestrator/service.py:721`) creates a new schema per reset and installs all steps, so the new table starts empty there. AI-34 must re-index after a reset (written into its plan).
- `check (dims = 768)` couples the table to one model; a model change is a new step (140 or higher), never an edit of step 110 (installed schemas would not re-run it).
- Step number collisions: AI-35 plans 120, AI-48 plans 130; 70 is `llm_calls`, and AI-20 and AI-59 both plan 80 (their problem, flagged in the report). Run `rg -n "^\([0-9]+," supabase/migrations` before picking numbers when other branches have merged.
- Owner: Lazare writes it, Nika reviews (schema is backend-owned). No `contracts.py` change.
