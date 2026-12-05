# D07 Security: private schema, RLS on, nothing for the public API roles Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Nobody holding the public Supabase anon key can read or write DARAJI data, on local or hosted, including schemas created later by demo reset.

**Architecture:** Fixes finding F1 (critical). Three layers: (1) default `DB_SCHEMA` becomes `daraji`, a schema the Supabase REST/GraphQL API does not expose (`[api] schemas = ["public", "graphql_public"]`), and new custom schemas get no default grants for `anon`/`authenticated`; (2) migration step 40 turns RLS on for every app table with no policies (deny all) and revokes every privilege from `anon` and `authenticated`, also for `daraji_admin`; (3) the frontend never uses Supabase (it calls `/api` only), so its `.env.example` drops the Supabase variables. The backend connects as `postgres` (local: `rolbypassrls = t`), so it is unaffected.

**Tech Stack:** PostgreSQL 17 RLS and grants, Supabase API roles (`anon`, `authenticated`, `service_role`), pytest.

**Spec:** `docs/plans/database/README.md` (F1); `CLAUDE.md`: "Service role key stays in the backend ... RLS on"; frontend rule "Call `/api/...` only. No secrets in the bundle."

## Global Constraints

- Requires D03 (step registry). Step number 40; this migration also locks `daraji_admin`.
- Evidence for F1 (local, 2026-12-05): `pg_default_acl` has `public|postgres|...anon=arwdDxtm/postgres,authenticated=arwdDxtm/postgres...`, i.e. any table created in `public` is fully writable by the API roles.
- SQL below run on local Postgres 17.11 (rolled back) on 2026-12-05: RLS on for all four tables; `SET ROLE anon` -> `permission denied for schema zz_new` and `permission denied for schema daraji_admin`.
- Never put `SUPABASE_SERVICE_ROLE_KEY` or the DB password in the frontend or the repo.

---

### Task 1: Tests first

**Files:**
- Create: `backend/tests/test_db_security.py`

- [ ] **Step 1: Write the tests**

```python
# backend/tests/test_db_security.py
"""D07: the Supabase API roles (anon, authenticated) get nothing; every app table has RLS on."""

from __future__ import annotations

import psycopg
import pytest
from psycopg import sql

from daraji_backend.orchestrator.db import DB

APP_TABLES = ["mandates", "orders", "photos", "audit_log"]


@pytest.fixture
def db(pg_schema):
    d = DB(*pg_schema)
    yield d
    d.close()


def test_rls_is_on_for_every_app_table(db):
    rows = db.conn.execute(
        "SELECT relname, relrowsecurity FROM pg_class WHERE relnamespace = %s::regnamespace AND relkind = 'r'",
        (db.schema,),
    ).fetchall()
    assert dict(rows) == {t: True for t in APP_TABLES}


@pytest.mark.parametrize("role", ["anon", "authenticated"])
@pytest.mark.parametrize("table", APP_TABLES)
def test_api_roles_cannot_read_app_tables(db, role, table):
    with db.conn.transaction():
        db.conn.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
        query = sql.SQL("SELECT 1 FROM {}.{} LIMIT 1").format(sql.Identifier(db.schema), sql.Identifier(table))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with db.conn.transaction():  # savepoint: keeps the outer transaction usable
                db.conn.execute(query)


@pytest.mark.parametrize("role", ["anon", "authenticated"])
def test_api_roles_cannot_use_the_installer(db, role):
    with db.conn.transaction():
        db.conn.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with db.conn.transaction():
                db.conn.execute("SELECT daraji_admin.install_schema('evil')")


def test_default_schema_is_private():
    from daraji_backend.config import Settings

    assert Settings(_env_file=None).DB_SCHEMA == "daraji"
```

- [ ] **Step 2: Run to verify they fail**

Run: `cd backend && uv run pytest tests/test_db_security.py -v`
Expected: `test_rls_is_on_for_every_app_table` FAIL (`False`), `test_default_schema_is_private` FAIL (`'public' == 'daraji'`). The role tests may already pass for random test schemas (custom schemas get no default grants): that is the point of layer 1, and step 40 makes it explicit.

### Task 2: Migration step 40

**Files:**
- Create: `supabase/migrations/<timestamp>_lockdown.sql` via `supabase migration new lockdown`

- [ ] **Step 1: Paste exactly**

```sql
-- D07: app schemas are private. RLS on with no policies (deny all) for every table, nothing granted to the
-- Supabase API roles. The backend connects as postgres, which bypasses RLS.
insert into daraji_admin.schema_steps (step_no, name, ddl) values
(40, 'lockdown', $ddl$
alter table %1$I.mandates enable row level security;
alter table %1$I.orders enable row level security;
alter table %1$I.photos enable row level security;
alter table %1$I.audit_log enable row level security;
do $do$
begin
    if exists (select 1 from pg_roles where rolname = 'anon') then
        revoke all on all tables in schema %1$I from anon, authenticated;
        revoke all on all sequences in schema %1$I from anon, authenticated;
        revoke all on all functions in schema %1$I from anon, authenticated;
        revoke all on schema %1$I from anon, authenticated;
        alter default privileges in schema %1$I revoke all on tables from anon, authenticated;
    end if;
end
$do$;
$ddl$)
on conflict (step_no) do nothing;

revoke all on schema daraji_admin from anon, authenticated;
revoke all on all tables in schema daraji_admin from anon, authenticated;
revoke all on all functions in schema daraji_admin from anon, authenticated;

select daraji_admin.upgrade_all();
```

- [ ] **Step 2: Apply and test**

Run: `supabase db reset && cd backend && uv run pytest tests/test_db_security.py -v`
Expected: everything passes except `test_default_schema_is_private` (Task 3).

- [ ] **Step 3: Commit**

```bash
git add supabase/migrations/ backend/tests/test_db_security.py
git -c commit.gpgsign=false commit -m "DB: RLS on and no grants for anon/authenticated in app schemas (step 40)"
```

### Task 3: Default schema `daraji`

**Files:**
- Modify: `backend/src/daraji_backend/config.py:36` -> `DB_SCHEMA: str = "daraji"`
- Modify: `backend/.env.example:52` -> `DB_SCHEMA=daraji` and the comment above it: `# Private schema (not exposed by the Supabase API). Demo reset creates daraji_r<time>.`
- Modify: `backend/.env.local` (not committed): `DB_SCHEMA=daraji`

- [ ] **Step 1:** Make the three edits.
- [ ] **Step 2:** `rg -n '"public"|DB_SCHEMA' backend/src backend/tests` and fix any test that asserts the old default (`tests/test_config.py` is the likely one: change the expected value to `"daraji"`).
- [ ] **Step 3:** Run `cd backend && uv run pytest -q` -> all green.
- [ ] **Step 4:** A stale `backend/data/active_schema` from an old demo reset is ignored automatically (`load_active_schema` only accepts names starting with `<DB_SCHEMA>_r`).
- [ ] **Step 5: Commit**

```bash
git add backend/src/daraji_backend/config.py backend/.env.example backend/tests/
git -c commit.gpgsign=false commit -m "Config: default DB_SCHEMA=daraji (private, not exposed by the Supabase API)"
```

### Task 4: Frontend never needs a Supabase key

**Files:**
- Modify: `frontend/.env.example` (your folder)

- [ ] **Step 1:** Delete the three lines under `# Supabase (public anon key only, never the service role key)` and replace them with:
  `# No Supabase settings: the browser talks only to /api; the backend owns the database.`
- [ ] **Step 2:** `rg -n "SUPABASE" frontend/src` -> no hits (nothing reads them).
- [ ] **Step 3:** Commit `git -c commit.gpgsign=false commit -am "Frontend: no Supabase keys in the browser, /api only"`

### Task 5: Prove it over HTTP (local, then hosted)

- [ ] **Step 1: Local REST check.** Start the backend once so `daraji` exists (`cd backend && ./run.sh`, stop it after it prints the API URL). Get the local anon key: `supabase status -o env | grep ANON_KEY` (local demo key, not secret). Then:

```bash
ANON=<local anon key>
curl -s -H "apikey: $ANON" -H "Authorization: Bearer $ANON" -H "Accept-Profile: daraji" http://127.0.0.1:54321/rest/v1/orders
```
Expected: an error JSON with code `PGRST106` saying the schema must be one of `public, graphql_public`. Same call without `Accept-Profile` for `/rest/v1/orders` -> `PGRST205`/`42P01` "could not find the table" (nothing in `public`).

- [ ] **Step 2: Hosted.** `supabase db push`, start the backend once against hosted (D01 Task 3), repeat the curl with the hosted URL and the hosted anon key (Dashboard -> Project Settings -> API). Same expected errors. Then switch back to local.
- [ ] **Step 3: Advisor.** Dashboard -> Advisors -> Security: no `rls_disabled_in_public` or `policy_exists_rls_disabled` findings. Screenshot for README.
- [ ] **Step 4: Secret scan before every push.**

```bash
git log -p origin/main..HEAD | /usr/bin/grep -nE 'sb_secret_|service_role|eyJhbGciOi[A-Za-z0-9_-]{30}|postgres(ql)?://[^ ]*:[^ @]{8,}@' | /usr/bin/grep -v -E '127\.0\.0\.1|example|<password>|pw@|p@db' 
```
Expected: no output.

- [ ] **Step 5:** ClickUp D07 -> `done` with the curl outputs pasted (no keys).

## Self-review

- Every table created by any step lives in a schema that gets step 40, including demo reset schemas (`install_schema` runs all steps) and test schemas.
- `public` stays empty: D01 Task 4 drops old hosted tables; nothing in the app writes to `public` once `DB_SCHEMA=daraji`.
- `service_role` is untouched on purpose (backend-only key, bypasses RLS); the backend uses the DB connection, not the key, today.
