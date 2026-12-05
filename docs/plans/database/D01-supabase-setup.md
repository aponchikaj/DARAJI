# D01 Supabase project + local setup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Local Supabase and a hosted Supabase project both work, and the backend can connect to either by changing one env var.

**Architecture:** Local Supabase (Docker, `supabase start`) for development and tests; a hosted project for the demo, reached through the session pooler (IPv4, port 5432) because the transaction pooler is refused by `pg.py` and the direct host is IPv6-only by default. A tiny `scripts/check_db.py` proves the connection without printing secrets.

**Tech Stack:** Supabase CLI 2.121, PostgreSQL 17, psycopg 3, pydantic-settings.

**Spec:** `docs/plans/database/README.md` (findings F10), `CLAUDE.md` (env and secrets rules), `backend/.env.example`.

## Global Constraints

- Repo is public: no password, connection string or key in any committed file, commit message, ClickUp comment or chat.
- Settings only through `backend/.env.local` (gitignored) read by `daraji_backend.config.Settings`.
- Hosted `DATABASE_URL` must not use port `6543` (refused by `pg.py`); use the session pooler on `5432` with `?sslmode=require`.
- Local is already running (`supabase status` works); do not run `supabase stop --no-backup` (it deletes local data).

---

### Task 1: Connection check script

**Files:**
- Create: `backend/scripts/check_db.py`
- Test: `backend/tests/test_check_db.py`

**Interfaces:**
- Consumes: `daraji_backend.config.Settings` (`DATABASE_URL`, `DB_SCHEMA`), `daraji_backend.orchestrator.pg.connect`
- Produces: `redact(url: str) -> str` and `main() -> int` in `scripts/check_db.py`; used again in D11.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_check_db.py
from scripts.check_db import redact


def test_redact_hides_password_and_keeps_host():
    url = "postgresql://postgres.abcd:secret-pass@aws-0-eu-central-1.pooler.supabase.com:5432/postgres?sslmode=require"
    out = redact(url)
    assert "secret-pass" not in out
    assert "aws-0-eu-central-1.pooler.supabase.com:5432" in out
    assert out.startswith("postgresql://postgres.abcd:***@")


def test_redact_url_without_password():
    assert redact("postgresql://127.0.0.1:54322/postgres") == "postgresql://127.0.0.1:54322/postgres"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/test_check_db.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'scripts.check_db'`

- [ ] **Step 3: Write the implementation**

```python
# backend/scripts/check_db.py
"""Check the database connection without printing secrets.

Run: uv run python -m scripts.check_db
"""

from __future__ import annotations

import re
import sys
import time

from daraji_backend.config import settings
from daraji_backend.orchestrator.pg import connect

_PASSWORD = re.compile(r"^(\w+://[^:/@]+):[^@]*@")


def redact(url: str) -> str:
    return _PASSWORD.sub(r"\1:***@", url)


def main() -> int:
    url = settings.DATABASE_URL
    print(f"DATABASE_URL = {redact(url)}  schema = {settings.DB_SCHEMA}")
    t0 = time.perf_counter()
    try:
        conn = connect(url, settings.DB_SCHEMA)
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL connect: {type(exc).__name__}: {exc}")
        return 1
    connect_ms = (time.perf_counter() - t0) * 1000
    t1 = time.perf_counter()
    for _ in range(10):
        conn.execute("SELECT 1").fetchone()
    rtt_ms = (time.perf_counter() - t1) * 100  # average of 10, in ms
    version = conn.execute("SHOW server_version").fetchone()[0]
    migrated = conn.execute("SELECT to_regnamespace('daraji_admin') IS NOT NULL").fetchone()[0]
    conn.close()
    print(f"OK  postgres {version}  connect {connect_ms:.0f} ms  round trip {rtt_ms:.1f} ms  migrations: {migrated}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run tests and the script against local**

Run: `cd backend && uv run pytest tests/test_check_db.py -v && uv run python -m scripts.check_db`
Expected: 2 passed; script prints `OK  postgres 17.x  connect <50 ms  round trip <2 ms  migrations: False` (False until D03).

- [ ] **Step 5: Commit**

```bash
git add backend/scripts/check_db.py backend/tests/test_check_db.py
git -c commit.gpgsign=false commit -m "DB: connection check script that never prints the password"
```

### Task 2: Create the hosted project

**Files:** none in the repo (dashboard + password manager).

- [ ] **Step 1:** supabase.com -> New project. Name `daraji`, region `Central EU (Frankfurt)` (closest to Tbilisi), generate a strong DB password and save it in a password manager immediately.
- [ ] **Step 2:** Project Settings -> General: copy the project ref (e.g. `abcdefghijklmnop`). Not secret, but keep it out of commits anyway.
- [ ] **Step 3:** Click **Connect** -> **Session pooler**. Copy the URI. It looks like
  `postgresql://postgres.<ref>:[YOUR-PASSWORD]@aws-0-eu-central-1.pooler.supabase.com:5432/postgres`.
  Confirm the port is `5432` (session), not `6543` (transaction).
- [ ] **Step 4:** Link the CLI (repo root): `supabase link --project-ref <ref>` and enter the DB password when asked.
  Expected: `Finished supabase link.`
- [ ] **Step 5:** Share the ref and password with Nika through the password manager or a private DM, never the repo.

### Task 3: Switch between local and hosted

**Files:**
- Modify: `backend/.env.local` (gitignored, do not commit)

- [ ] **Step 1:** Keep the local URL as the default line and add the hosted one commented out:

```
DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:54322/postgres
# Hosted (demo): session pooler, IPv4, keeps search_path
# DATABASE_URL=postgresql://postgres.<ref>:<password>@aws-0-eu-central-1.pooler.supabase.com:5432/postgres?sslmode=require
```

- [ ] **Step 2:** Swap the comment, run `cd backend && uv run python -m scripts.check_db`.
  Expected: `OK  postgres 17.x ... round trip <N> ms`. Write the round-trip number into ClickUp D01 (D09 uses it to decide on optimizations).
- [ ] **Step 3:** If it fails with `connection refused`/`timeout`: wrong host or port; with `password authentication failed`: user must be `postgres.<ref>`, not `postgres`; with `Network is unreachable` on `db.<ref>.supabase.co`: that is the IPv6-only direct host, use the pooler URI.
- [ ] **Step 4:** Swap back to local. Do not push migrations to hosted yet (D03 Task 5 does that).

### Task 4: Hosted project hygiene check

- [ ] **Step 1:** Dashboard -> Table Editor: the `public` schema must be empty. If old tables from earlier experiments exist (`orders`, `audit_log`, ...), screenshot them for the team, then drop them in the SQL editor:
  `drop table if exists public.photos, public.orders, public.mandates, public.audit_log cascade; drop sequence if exists public.mandate_seq, public.order_seq;`
- [ ] **Step 2:** Dashboard -> Authentication: nothing to configure (DARAJI has no user auth; say so in README, D11).
- [ ] **Step 3:** Move ClickUp D01 to `done`, paste the measured round trip.

## Self-review

- Covers ClickUp D01 scope: hosted project, local CLI (already running), env vars, team access, connectivity check.
- `.env.example` already lists `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`; no change needed here (D07 changes `DB_SCHEMA`).
