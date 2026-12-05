# D03 Migrations: schema owned by supabase/migrations Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** All DDL lives in versioned SQL migrations; the app only calls `daraji_admin.install_schema(<schema>)`, which still works for runtime schemas (demo reset, per-test schemas).

**Architecture:** A private schema `daraji_admin` holds a step registry (`schema_steps`: numbered DDL templates where `%1$I` is the target schema) and `installed_steps` (which steps ran on which schema, keyed by schema oid). `install_schema(target)` applies missing steps in order under an advisory lock; `upgrade_all()` brings every installed schema up to date. This migration registers step 10 (core tables, with the type and index fixes from finding F7 and JSONB consistency checks from F8) and step 20 (audit log, unchanged behavior). Later migrations (D04, D05, D07) only add steps and call `upgrade_all()`.

**Tech Stack:** Supabase CLI migrations, PostgreSQL 17 PL/pgSQL, psycopg 3.

**Spec:** `docs/plans/database/README.md` (findings F2, F7, F8; target design 1-2). Project rule in `CLAUDE.md`: "Schema changes only as SQL files in `supabase/migrations/`, never ad-hoc DDL."

## Global Constraints

- Behavior must not change for the rest of the backend: same table and column names, same sequences (`mandate_seq`, `order_seq` start 1001), same audit hash input (`ts`, `detail` stay `text`).
- `DB`, `AuditLog`, `connect()` keep their public signatures (`DB(url, schema)`, `AuditLog(conn, lock)`, `connect(url, schema)`).
- All 181 existing tests stay green. Touches Nika's files (`pg.py`, `db.py`, `log.py`): send him the diff before merging into `main`.
- Inside a `ddl` template a literal percent sign is written `%%`.
- The SQL below was run on local Postgres 17.11 in a rolled-back transaction on 2026-12-05: install, idempotent re-install (0 steps), drop + re-create schema (re-installs), invalid name rejected, mismatched JSONB rejected.

---

### Task 1: Write the migration

**Files:**
- Create: `supabase/migrations/<timestamp>_daraji_admin_and_core.sql` (CLI picks the timestamp)

**Interfaces:**
- Produces (SQL): `daraji_admin.install_schema(target text) returns int` (number of steps applied), `daraji_admin.upgrade_all() returns void`, tables `daraji_admin.schema_steps(step_no int PK, name text UNIQUE, ddl text)`, `daraji_admin.installed_steps(schema_name text, schema_oid oid, step_no int, applied_at timestamptz)`. Step numbers 10 and 20 are taken; D04 uses 25, D05 uses 30, D07 uses 40.

- [ ] **Step 1: Create the file**

Run (repo root): `supabase migration new daraji_admin_and_core`
Expected: `Created new migration at supabase/migrations/2026120XXXXXXX_daraji_admin_and_core.sql`

- [ ] **Step 2: Paste this exact content into it**

```sql
-- DARAJI: admin schema + step registry + core tables + audit log.
-- App code never runs DDL: it calls daraji_admin.install_schema(<schema>).
-- Inside ddl templates %1$I is the target schema; write a literal percent sign as %%.

create schema if not exists daraji_admin;
revoke all on schema daraji_admin from public;

create table if not exists daraji_admin.schema_steps (
    step_no int primary key,
    name text not null unique,
    ddl text not null
);

create table if not exists daraji_admin.installed_steps (
    schema_name text not null,
    schema_oid oid not null,    -- a dropped and re-created schema gets a new oid: its old rows are stale
    step_no int not null references daraji_admin.schema_steps (step_no),
    applied_at timestamptz not null default now(),
    primary key (schema_name, step_no)
);

create or replace function daraji_admin.install_schema(target text)
returns int
language plpgsql
as $$
declare
    s record;
    target_oid oid;
    applied int := 0;
begin
    if target !~ '^[a-z_][a-z0-9_]{0,62}$' then
        raise exception 'invalid schema name %', target;
    end if;
    perform pg_advisory_xact_lock(hashtext('daraji_admin.install_schema'));
    if to_regnamespace(target) is null then
        execute format('create schema %I', target);
    end if;
    target_oid := to_regnamespace(target)::oid;
    delete from daraji_admin.installed_steps where schema_name = target and schema_oid <> target_oid;
    for s in
        select st.step_no, st.ddl
        from daraji_admin.schema_steps st
        where not exists (
            select 1 from daraji_admin.installed_steps i
            where i.schema_name = target and i.step_no = st.step_no
        )
        order by st.step_no
    loop
        execute format(s.ddl, target);
        insert into daraji_admin.installed_steps (schema_name, schema_oid, step_no) values (target, target_oid, s.step_no);
        applied := applied + 1;
    end loop;
    return applied;
end
$$;

create or replace function daraji_admin.upgrade_all()
returns void
language plpgsql
as $$
declare
    t text;
begin
    delete from daraji_admin.installed_steps i
    where to_regnamespace(i.schema_name) is null or to_regnamespace(i.schema_name)::oid <> i.schema_oid;
    for t in select distinct schema_name from daraji_admin.installed_steps loop
        perform daraji_admin.install_schema(t);
    end loop;
end
$$;

revoke all on all functions in schema daraji_admin from public;

insert into daraji_admin.schema_steps (step_no, name, ddl) values
(10, 'core_tables', $ddl$
create sequence if not exists %1$I.mandate_seq start 1001;
create sequence if not exists %1$I.order_seq start 1001;

create table if not exists %1$I.mandates (
    mandate_id text primary key,
    status text not null check (status in ('draft', 'active', 'closed')),
    data jsonb not null check (jsonb_typeof(data) = 'object'),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    constraint mandates_data_matches check (data ->> 'mandate_id' = mandate_id and data ->> 'status' = status)
);

create table if not exists %1$I.orders (
    order_id text primary key,
    mandate_id text not null references %1$I.mandates (mandate_id) on delete restrict,
    state text not null check (state in (
        'MANDATE_SET', 'CHECKOUT_READY', 'APPROVAL_PENDING', 'PAYMENT_CREATED', 'HELD', 'INSPECTING',
        'CAPTURED', 'PARTIAL_CAPTURED', 'RELEASED', 'HUMAN_REVIEW', 'PAYMENT_FAILED', 'DENIED'
    )),
    pay_id text unique,
    data jsonb not null check (jsonb_typeof(data) = 'object'),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    constraint orders_data_matches check (
        data ->> 'order_id' = order_id
        and data ->> 'mandate_id' = mandate_id
        and data ->> 'state' = state
        and (data ->> 'pay_id') is not distinct from pay_id
    )
);
create index if not exists orders_mandate on %1$I.orders (mandate_id);
create index if not exists orders_state on %1$I.orders (state);

create table if not exists %1$I.photos (
    photo_id bigint generated always as identity primary key,
    order_id text not null references %1$I.orders (order_id) on delete restrict,
    sha256 text not null check (length(sha256) > 0),
    path text not null,
    created_at timestamptz not null default now()
);
create index if not exists photos_order on %1$I.photos (order_id, photo_id);
create index if not exists photos_sha on %1$I.photos (sha256);
$ddl$),
(20, 'audit_log', $ddl$
create table if not exists %1$I.audit_log (
    seq bigint generated always as identity primary key,
    ts text not null,           -- text on purpose: the hash covers these exact bytes
    order_id text,
    actor text not null,
    action text not null,
    detail text not null,       -- canonical JSON text, same reason as ts
    prev_hash text not null check (prev_hash ~ '^[0-9a-f]{64}$'),
    hash text not null unique check (hash ~ '^[0-9a-f]{64}$')
);
create index if not exists audit_log_order_seq on %1$I.audit_log (order_id, seq);

create or replace function %1$I.audit_log_append_only() returns trigger
language plpgsql as $fn$
begin
    raise exception 'audit_log is append-only';
end
$fn$;
create or replace trigger audit_no_update before update or delete on %1$I.audit_log
    for each row execute function %1$I.audit_log_append_only();
create or replace trigger audit_no_truncate before truncate on %1$I.audit_log
    for each statement execute function %1$I.audit_log_append_only();
$ddl$)
on conflict (step_no) do nothing;

select daraji_admin.upgrade_all();
```

- [ ] **Step 3: Apply it locally**

Run (repo root): `supabase db reset`
Expected: ends with `Finished supabase db reset on branch ...` and no `ERROR`. (This wipes local data; local has only test data.)

- [ ] **Step 4: Smoke-check in SQL**

Run:
```bash
psql postgresql://postgres:postgres@127.0.0.1:54322/postgres -c "select daraji_admin.install_schema('zz_check');" -c "select daraji_admin.install_schema('zz_check');" -c "select tablename from pg_tables where schemaname='zz_check' order by 1;" -c "drop schema zz_check cascade;"
```
Expected: `2`, then `0`, then `audit_log, mandates, orders, photos`.

- [ ] **Step 5: Commit**

```bash
git add supabase/migrations/
git -c commit.gpgsign=false commit -m "DB: migration with daraji_admin step registry, core tables and audit log"
```

### Task 2: Tests for the installer (they fail until Task 3)

**Files:**
- Create: `backend/tests/test_schema_install.py`

**Interfaces:**
- Consumes: `install_schema(conn: psycopg.Connection, schema: str) -> int` from `daraji_backend.orchestrator.pg` (Task 3 creates it).

- [ ] **Step 1: Write the tests**

```python
# backend/tests/test_schema_install.py
"""D03: the schema comes from supabase/migrations via daraji_admin.install_schema()."""

from __future__ import annotations

import psycopg
import pytest
from psycopg import sql

from daraji_backend.contracts import OrderState
from daraji_backend.orchestrator.db import DB
from daraji_backend.orchestrator.pg import connect, install_schema

TABLES = {"mandates", "orders", "photos", "audit_log"}


def tables(conn: psycopg.Connection, schema: str) -> set[str]:
    rows = conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = %s", (schema,)).fetchall()
    return {r[0] for r in rows}


def test_db_start_installs_all_tables(pg_schema):
    url, schema = pg_schema
    d = DB(url, schema)
    assert tables(d.conn, schema) == TABLES
    d.close()


def test_install_is_idempotent(pg_schema):
    url, schema = pg_schema
    conn = connect(url, schema)
    assert install_schema(conn, schema) >= 2
    assert install_schema(conn, schema) == 0
    conn.close()


def test_reinstall_after_schema_dropped(pg_schema):
    url, schema = pg_schema
    conn = connect(url, schema)
    install_schema(conn, schema)
    conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
    assert install_schema(conn, schema) >= 2
    assert tables(conn, schema) == TABLES
    conn.close()


def test_state_check_lists_every_order_state(pg_schema):
    url, schema = pg_schema
    d = DB(url, schema)
    condef = d.conn.execute(
        "SELECT pg_get_constraintdef(c.oid) FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid "
        "WHERE t.relname = 'orders' AND t.relnamespace = %s::regnamespace AND c.contype = 'c' "
        "AND pg_get_constraintdef(c.oid) LIKE %s",
        (schema, "%state = ANY%"),
    ).fetchone()[0]
    for s in OrderState:
        assert f"'{s.value}'" in condef, s
    d.close()


def test_jsonb_copy_must_match_columns(pg_schema):
    url, schema = pg_schema
    d = DB(url, schema)
    d.conn.execute(
        """INSERT INTO mandates (mandate_id, status, data) VALUES ('M1', 'active', '{"mandate_id":"M1","status":"active"}')"""
    )
    with pytest.raises(psycopg.errors.CheckViolation):
        d.conn.execute(
            "INSERT INTO orders (order_id, mandate_id, state, data) VALUES "
            """('O1', 'M1', 'HELD', '{"order_id":"O1","mandate_id":"M1","state":"CAPTURED"}')"""
        )
    d.close()


def test_sql_installer_rejects_bad_schema_name(pg_schema):
    url, schema = pg_schema
    conn = connect(url, schema)
    with pytest.raises(psycopg.errors.RaiseException, match="invalid schema name"):
        conn.execute("SELECT daraji_admin.install_schema('Bad;name')")
    conn.close()
```

- [ ] **Step 2: Run to verify it fails**

Run: `cd backend && uv run pytest tests/test_schema_install.py -v`
Expected: FAIL at import: `ImportError: cannot import name 'install_schema' from 'daraji_backend.orchestrator.pg'`

### Task 3: App calls the installer instead of running DDL

**Files:**
- Modify: `backend/src/daraji_backend/orchestrator/pg.py` (add `MIGRATIONS_MISSING`, `install_schema`)
- Modify: `backend/src/daraji_backend/orchestrator/db.py` (delete `_STATES`, `SCHEMA`, the `DDL_LOCK_KEY` import; rewrite `_ensure_tables`; `photos()` returns ISO text)
- Modify: `backend/src/daraji_backend/audit/log.py` (delete `SCHEMA`; rewrite `ensure_schema`; keep `GENESIS`, `CHAIN_LOCK_KEY`; `DDL_LOCK_KEY` can go once nothing imports it)

**Interfaces:**
- Produces: `install_schema(conn: psycopg.Connection, schema: str) -> int` and `MIGRATIONS_MISSING: str` in `pg.py`.

- [ ] **Step 1: `pg.py`, append**

```python
MIGRATIONS_MISSING = (
    "Database migrations are missing (no daraji_admin.install_schema). "
    "Local: run `supabase db reset` from the repo root. Hosted: `supabase db push`."
)


def install_schema(conn: psycopg.Connection, schema: str) -> int:
    """Create or upgrade the app tables in `schema` from the migration step registry. Returns steps applied."""
    validate_schema(schema)
    try:
        return conn.execute("SELECT daraji_admin.install_schema(%s)", (schema,)).fetchone()[0]
    except (psycopg.errors.InvalidSchemaName, psycopg.errors.UndefinedFunction) as exc:
        raise RuntimeError(MIGRATIONS_MISSING) from exc
```

- [ ] **Step 2: `db.py`**

Replace the module docstring's second paragraph with `Tables come from supabase/migrations (daraji_admin.install_schema); this module never runs DDL.`
Delete `_STATES = ...` and the whole `SCHEMA = f"""..."""` block. Change the imports:

```python
from daraji_backend.audit.log import AuditLog
from daraji_backend.contracts import OpenMandate, Order, OrderState
from daraji_backend.orchestrator.pg import connect, install_schema, use_schema
```

Replace `_ensure_tables`:

```python
    def _ensure_tables(self) -> None:
        with self.lock:
            install_schema(self.conn, self.schema)
```

In `photos()`, return text timestamps as before (the column is now `timestamptz`):

```python
        return [{"sha256": r[0], "path": r[1], "created_at": r[2].isoformat()} for r in rows]
```

`OrderState` stays imported: `list_orders()` uses it in its signature.

- [ ] **Step 3: `audit/log.py`**

Delete the `SCHEMA = """..."""` block and `DDL_LOCK_KEY`. Add the import and rewrite `ensure_schema`:

```python
from daraji_backend.orchestrator.pg import install_schema
```

```python
    def ensure_schema(self) -> None:
        """Tables come from supabase/migrations; install or upgrade them in the current schema."""
        with self.lock:
            schema = self.conn.execute("SELECT current_schema()").fetchone()[0]
            install_schema(self.conn, schema)
```

Run: `rg -n "DDL_LOCK_KEY|SCHEMA\b" backend/src backend/tests`
Expected: no hits except `DB_SCHEMA` settings and test helper names.

- [ ] **Step 4: Run the new tests**

Run: `cd backend && uv run pytest tests/test_schema_install.py -v`
Expected: 6 passed.

- [ ] **Step 5: Run the whole suite + lint**

Run: `cd backend && uv run pytest -q && uv run ruff check . && uv run ruff format --check .`
Expected: all passed (181 + 6 + earlier new tests), ruff clean. If a test fails with `orders_data_matches`, the code saved an order whose JSONB and columns disagree: that is a real bug, report it to Nika instead of loosening the check.

- [ ] **Step 6: Commit**

```bash
git add backend/src/daraji_backend/orchestrator/pg.py backend/src/daraji_backend/orchestrator/db.py backend/src/daraji_backend/audit/log.py backend/tests/test_schema_install.py
git -c commit.gpgsign=false commit -m "DB: app installs tables via daraji_admin.install_schema, no DDL in Python"
```

### Task 4: Missing-migration message

**Files:**
- Test: `backend/tests/test_schema_install.py` (append)

- [ ] **Step 1: Write the test**

```python
def test_missing_installer_gives_clear_error(pg_schema):
    from daraji_backend.orchestrator import pg

    _, schema = pg_schema

    class FakeConn:
        def execute(self, *_a, **_k):
            raise psycopg.errors.UndefinedFunction("function daraji_admin.install_schema(unknown) does not exist")

    with pytest.raises(RuntimeError, match="supabase db reset"):
        pg.install_schema(FakeConn(), schema)
```

- [ ] **Step 2: Run** `cd backend && uv run pytest tests/test_schema_install.py::test_missing_installer_gives_clear_error -v` -> PASS (Task 3 already handles it).
- [ ] **Step 3: Commit** `git -c commit.gpgsign=false commit -am "Test: clear error when migrations are missing"`

### Task 5: Hosted project

- [ ] **Step 1:** (repo root) `supabase db push` -> lists the new migration, answer `Y`. Expected `Finished supabase db push.`
- [ ] **Step 2:** Point `backend/.env.local` at hosted (D01 Task 3), run `cd backend && uv run python -m scripts.check_db` -> `migrations: True`. Switch back to local.
- [ ] **Step 3:** Move ClickUp D03 to `review`, tag Nika.

## Self-review

- F2 (DDL in app) -> Tasks 1 and 3. F7 (types/indexes): `photos.created_at timestamptz`, identity columns, `photos(order_id, photo_id)`, `audit_log(order_id, seq)` replaces `audit_log(order_id)`. F8 (JSONB vs columns) -> `*_data_matches` checks + test.
- `photos()` keeps returning ISO strings, so `/api/orders/{id}/bundle` output does not change shape.
- Names used later: `install_schema` (pg.py), step numbers 25/30/40, `daraji_admin.upgrade_all()`.
