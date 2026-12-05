# D11 Demo-day database fallback + README database section Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The live demo cannot be killed by the database (bad wifi, paused project), and the README explains the data layer in a way judges can check.

**Architecture:** Two database targets, switched by one line in `backend/.env.local`: hosted Supabase (default for the demo if D09's benchmark says it is fast enough) and local Supabase (fallback, needs only Docker on the laptop). A pre-demo checklist script reuses `scripts/check_db.py`. The README gets a short "Database" section and the real-vs-mocked lines for the data layer.

**Tech Stack:** Supabase CLI, `scripts/check_db.py` (D01), `scripts/db_bench.py` (D09), Markdown.

**Spec:** `docs/plans/database/README.md`; `CLAUDE.md` README rules ("README must separate real vs mocked"); hackathon brief (stability, failure scenarios).

## Global Constraints

- No secrets in README or scripts.
- Decision input: D09 Task 5 numbers. Rule: hosted write p50 < 150 ms and poll p50 < 80 ms -> demo on hosted, else demo on local.
- Free Supabase projects pause after a period of inactivity: open the dashboard the morning of 6 Dec.

---

### Task 1: Pre-demo checklist (run 30 min before the final, and before recording the video)

**Files:**
- Create: `docs/plans/database/demo-day-checklist.md`

- [ ] **Step 1: Write the checklist**

```markdown
# Demo-day database checklist

1. Dashboard: project is Active (not Paused). If paused: Restore, wait for green.
2. `cd backend && uv run python -m scripts.check_db` with the demo DATABASE_URL -> `OK ... migrations: True`.
3. `uv run python -m scripts.db_bench` -> numbers within the D09 rule. If not: switch to local (step 6).
4. Start the backend, `curl -s localhost:8000/api/health` -> ok.
5. `curl -s "localhost:8000/api/audit?full=true" | head -c 200` -> `"chain_ok":true`.
6. Fallback to local: `supabase start` (repo root) -> `supabase db reset` -> in backend/.env.local swap DATABASE_URL to
   `postgresql://postgres:postgres@127.0.0.1:54322/postgres` -> restart backend -> repeat steps 2, 4, 5.
7. Press "demo reset" once in the UI so the run starts from empty tables.
```

- [ ] **Step 2: Rehearse the fallback once** with a stopwatch (target under 2 minutes) and write the time into ClickUp D11.
- [ ] **Step 3: Commit** `git add docs/plans/database/demo-day-checklist.md && git -c commit.gpgsign=false commit -m "Docs: demo-day database checklist"`

### Task 2: README database section

**Files:**
- Modify: `backend/README.md` (replace the 3-line "Database:" paragraph near the top)
- Modify: `README.md` (root) real-vs-mocked list, if present

- [ ] **Step 1:** Replace the backend README paragraph with:

```markdown
### Database

PostgreSQL 17 on Supabase (hosted for the demo, `supabase start` locally). Details and diagram: [docs/DATABASE.md](../docs/DATABASE.md).

- Schema comes only from `supabase/migrations/`. The backend calls `daraji_admin.install_schema('<DB_SCHEMA>')` at startup and never runs DDL itself.
- App data lives in the private schema `daraji` (not exposed by the Supabase API); RLS is on for every table and the API roles `anon`/`authenticated` have no rights. The browser never talks to Supabase.
- The audit log is append-only (triggers) and SHA-256 hash-chained; Postgres also refuses a row whose `prev_hash` does not link. `GET /api/audit?full=true` re-checks the whole chain.
- Order rules are enforced twice: in Python, and in Postgres (allowed state transitions, one active payment per mandate, amounts).
- Connection: direct or session pooler (port 5432) with `?sslmode=require`. The transaction pooler (6543) is refused.
- Setup: `supabase start && supabase db reset` (repo root), then `uv run python -m scripts.check_db`.
- Known limits: one shared synchronous connection (enough for a single-user demo); photos on the backend disk unless `PHOTO_STORE=supabase`.
```

- [ ] **Step 2:** In the root README "real vs mocked" list add: `Real: PostgreSQL on Supabase (migrations, RLS, append-only hash-chained audit log, DB-level order rules).` and, if D06 was skipped, `Photos stored on the backend disk (Supabase Storage supported but off).`
- [ ] **Step 3:** Commit `git -c commit.gpgsign=false commit -am "README: database section and real-vs-mocked lines"`

### Task 3: Close out the database track

- [ ] **Step 1:** Full check from a clean local DB:

```bash
supabase db reset
cd backend && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && ./smoke.sh
```

Expected: all green.

- [ ] **Step 2:** Push `lazare`, open a PR into `main` titled `Database: migrations, RLS, DB-level rules, audit hardening`, list the touched backend files and ask Nika to review.
- [ ] **Step 3:** ClickUp: D11 -> `done`; check every D-task status matches reality.

## Self-review

- Covers ClickUp D11: rehearsal on local (Task 1), paused-project check (checklist item 1), README section (Task 2).
- The checklist is the single place the team looks at on demo day; it only uses commands defined in D01, D09 and the existing backend.
