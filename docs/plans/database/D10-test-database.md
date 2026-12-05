# D10 Test database for pytest Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tests can never touch the hosted demo database, and they say clearly when local migrations are missing.

**Architecture:** Most of D10 already exists (Nika): `tests/conftest.py` builds a random schema per test on `TEST_DATABASE_URL` (default local Supabase `127.0.0.1:54322`) and drops it afterwards. Two gaps: (1) nothing stops `TEST_DATABASE_URL` from pointing at the hosted project, where tests would create and drop schemas; (2) after D03 every test needs the `daraji_admin` migrations, and today a missing migration would show up as dozens of confusing errors.

**Tech Stack:** pytest 8, pytest-asyncio, psycopg 3, local Supabase.

**Spec:** `docs/plans/database/README.md` sections 3 and 5; ClickUp D10.

## Global Constraints

- Tests never read `backend/.env` / `.env.local` (already enforced in `conftest.py`, keep it).
- Remote test DB only with an explicit opt-in env var `ALLOW_REMOTE_TEST_DB=1`.
- Do not slow the suite: one admin connection check per session, not per test.

---

### Task 1: Refuse a non-local test database

**Files:**
- Create: `backend/tests/dbguard.py` (plain helper module: importing `conftest` from a test can register fixtures twice)
- Modify: `backend/tests/conftest.py` (the `TEST_DATABASE_URL = ...` block, around lines 22-25)
- Test: `backend/tests/test_conftest_guard.py`

**Interfaces:**
- Produces: `is_local_db(url: str) -> bool` in `tests/dbguard.py`

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_conftest_guard.py
from tests.dbguard import is_local_db


def test_local_urls_are_local():
    assert is_local_db("postgresql://postgres:postgres@127.0.0.1:54322/postgres")
    assert is_local_db("postgresql://postgres:postgres@localhost:54322/postgres")


def test_hosted_urls_are_not_local():
    assert not is_local_db("postgresql://postgres.abcd:pw@aws-0-eu-central-1.pooler.supabase.com:5432/postgres")
    assert not is_local_db("postgresql://postgres:pw@db.abcd.supabase.co:5432/postgres")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/test_conftest_guard.py -v`
Expected: FAIL with `ImportError: cannot import name 'is_local_db'`

- [ ] **Step 3: Implement**

```python
# backend/tests/dbguard.py
from urllib.parse import urlparse

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "host.docker.internal"}


def is_local_db(url: str) -> bool:
    return (urlparse(url).hostname or "") in LOCAL_HOSTS
```

In `conftest.py`, add `from tests.dbguard import is_local_db  # noqa: E402` next to the other late imports and replace the `TEST_DATABASE_URL = (...)` statement:

```python
TEST_DATABASE_URL = (
    os.environ.get("TEST_DATABASE_URL") or config.Settings(_env_file=None).DATABASE_URL
)  # local `supabase start`
if not is_local_db(TEST_DATABASE_URL) and os.environ.get("ALLOW_REMOTE_TEST_DB") != "1":
    raise pytest.UsageError(
        "TEST_DATABASE_URL is not local. Tests create and drop schemas; "
        "set ALLOW_REMOTE_TEST_DB=1 only for a throwaway database."
    )
```

Note: `tests/__init__.py` already exists, so `tests.dbguard` is importable.

- [ ] **Step 4: Run tests**

Run: `cd backend && uv run pytest tests/test_conftest_guard.py -v && TEST_DATABASE_URL=postgresql://x:y@db.abc.supabase.co:5432/postgres uv run pytest -q 2>&1 | tail -3`
Expected: 2 passed; second command stops at collection with `TEST_DATABASE_URL is not local`.

- [ ] **Step 5: Commit**

```bash
git add backend/tests/dbguard.py backend/tests/conftest.py backend/tests/test_conftest_guard.py
git -c commit.gpgsign=false commit -m "Tests: refuse a non-local TEST_DATABASE_URL unless ALLOW_REMOTE_TEST_DB=1"
```

### Task 2: Clear message when migrations are missing (do this right after D03 lands)

**Files:**
- Modify: `backend/tests/conftest.py` fixture `pg_schema`

**Interfaces:**
- Consumes: `daraji_admin.install_schema(text)` from D03 migration.

- [ ] **Step 1: Write the failing check by hand**

Run (repo root): `psql postgresql://postgres:postgres@127.0.0.1:54322/postgres -c "drop schema daraji_admin cascade"` then `cd backend && uv run pytest tests/test_db_pg.py -q 2>&1 | tail -5`
Expected now: many errors mentioning `daraji_admin` (this is the confusing output we fix). Restore with `supabase db reset`.

- [ ] **Step 2: Add a session-scoped check and use it from `pg_schema`**

```python
@pytest.fixture(scope="session")
def _migrations_applied():
    import psycopg

    try:
        conn = psycopg.connect(TEST_DATABASE_URL, autocommit=True, connect_timeout=3)
    except psycopg.OperationalError as exc:
        pytest.skip(f"Postgres მიუწვდომელია ({TEST_DATABASE_URL}): {exc}")
    ok = conn.execute("SELECT to_regprocedure('daraji_admin.install_schema(text)') IS NOT NULL").fetchone()[0]
    conn.close()
    if not ok:
        pytest.exit("Local DB has no DARAJI migrations. Run `supabase db reset` from the repo root.", returncode=2)


@pytest.fixture
def pg_schema(_migrations_applied):
    ...  # body unchanged
```

- [ ] **Step 3: Verify**

Run: drop `daraji_admin` as in Step 1, then `cd backend && uv run pytest -q 2>&1 | tail -3`
Expected: one line `Local DB has no DARAJI migrations. Run supabase db reset ...`, exit code 2.
Then `supabase db reset && cd backend && uv run pytest -q` -> all green.

- [ ] **Step 4: Commit**

```bash
git add backend/tests/conftest.py
git -c commit.gpgsign=false commit -m "Tests: stop early with a clear message when local migrations are missing"
```

### Task 3: Document the test database

**Files:**
- Modify: `backend/README.md` "Checks" table, row `uv run pytest`

- [ ] **Step 1:** Change the "Needs" cell to: `local Supabase with migrations: supabase start && supabase db reset (repo root). TEST_DATABASE_URL must be local.`
- [ ] **Step 2:** Commit: `git -c commit.gpgsign=false commit -am "README: how tests get their database"`

## Self-review

- ClickUp D10 asked for: fixture on local Supabase (exists), per-test isolation (exists, random schema + drop), guard against hosted URL (Task 1), short doc (Task 3). Added: migration precondition (Task 2), needed because D03 moves DDL into migrations.
