# D08 Seed + demo reset Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Demo reset gives a fresh, fully protected schema every time, keeps every old audit row, and the same scenario gives the same result twice in a row.

**Architecture:** Demo reset already exists (Nika, `service.demo_reset()`): releases held money, writes `demo_reset_to` in the old chain, switches to a new schema `<DB_SCHEMA>_r<timestamp>`, writes `demo_reset` with the old chain's last hash in the new chain, saves the active schema name to `backend/data/active_schema`. After D03 the new schema is built by `daraji_admin.install_schema`, so it gets every step (tables, chain link, guards, RLS). This task proves that with tests, adds an empty `supabase/seed.sql` so `supabase db reset` stops warning, and records the decision that catalogs and price history stay JSON files.

**Tech Stack:** pytest-asyncio harness `h` (`tests/conftest.py`), `psycopg.sql` for identifiers, Supabase CLI seed.

**Spec:** `docs/plans/database/README.md`; ClickUp D08; `CLAUDE.md` "Demo must ... go the same way every run".

## Global Constraints

- Reset never deletes or edits audit rows (old schemas stay).
- Merchant catalogs (`merchants/data/*.json`) and price history (`policy/data/price_history.json`) stay JSON: they are mock data the README lists as mocked; moving them to tables adds risk for no demo value.
- Schema names in SQL go through `psycopg.sql.Identifier`, never string formatting.
- Requires D03 + D07 merged (otherwise the RLS assertion below fails).

---

### Task 1: Tests for reset

**Files:**
- Create: `backend/tests/test_demo_reset_db.py`

**Interfaces:**
- Consumes: harness `h` (`h.service.demo_reset() -> dict` with keys `schema`, `previous_schema`, `previous_last_hash`, `released_holds`; `h.service.db.schema`; `h.held()`), `AuditLog.entries(order_id=None, limit=500)`, `AuditLog.verify_chain()`.

- [ ] **Step 1: Write the tests**

```python
# backend/tests/test_demo_reset_db.py
"""D08: demo reset builds a complete, locked-down schema and keeps the old audit chain."""

from __future__ import annotations

from psycopg import sql

from daraji_backend.contracts import OrderState as S


def _steps(conn, schema: str) -> list[int]:
    rows = conn.execute(
        "SELECT step_no FROM daraji_admin.installed_steps WHERE schema_name = %s ORDER BY step_no", (schema,)
    ).fetchall()
    return [r[0] for r in rows]


def _old_chain(conn, schema: str) -> list[tuple[str, str]]:
    query = sql.SQL("SELECT action, hash FROM {}.audit_log ORDER BY seq").format(sql.Identifier(schema))
    return conn.execute(query).fetchall()


async def test_reset_schema_gets_every_step(h):
    old = h.service.db.schema
    result = await h.service.demo_reset()
    new = h.service.db.schema
    assert new == result["schema"] and new.startswith(f"{old}_r")
    conn = h.service.db.conn
    assert _steps(conn, new) == _steps(conn, old)
    rls = conn.execute(
        "SELECT bool_and(relrowsecurity) FROM pg_class WHERE relnamespace = %s::regnamespace AND relkind = 'r'",
        (new,),
    ).fetchone()[0]
    assert rls is True


async def test_reset_keeps_old_audit_and_links_chains(h):
    order = await h.held()
    old = h.service.db.schema
    before = len(h.service.audit.entries(limit=10_000))
    result = await h.service.demo_reset()
    old_rows = _old_chain(h.service.db.conn, old)
    assert len(old_rows) > before  # nothing deleted; release + demo_reset_to were appended
    assert old_rows[-1][0] == "demo_reset_to"
    assert order.order_id in result["released_holds"]
    first = h.service.audit.entries(limit=1)[0]
    assert first["action"] == "demo_reset"
    assert first["detail"]["previous_schema"] == old
    assert first["detail"]["previous_last_hash"] == old_rows[-1][1]
    assert h.service.audit.verify_chain() == (True, None)
    assert h.service.db.get_order(order.order_id) is None  # new schema starts empty


async def test_same_scenario_twice_gives_same_result(h):
    first = await h.held()
    await h.service.demo_reset()
    second = await h.held()
    assert first.state == second.state == S.HELD
    assert first.total == second.total and first.merchant_id == second.merchant_id
    assert second.order_id == first.order_id  # fresh sequences in the new schema
```

- [ ] **Step 2: Run**

Run: `cd backend && uv run pytest tests/test_demo_reset_db.py -v`
Expected after D03 + D07: all pass. Before D03: `test_reset_schema_gets_every_step` fails (`relation "daraji_admin.installed_steps" does not exist`). If `test_same_scenario_twice_gives_same_result` fails on `order_id`, the sequences are not per schema: check `mandate_seq`/`order_seq` come from step 10 and `next_id` runs after `switch_schema` changed `search_path`. If it fails on merchant stock, the merchants' `demo_reset` tool did not restore stock: tell Nika.

- [ ] **Step 3: Commit**

```bash
git add backend/tests/test_demo_reset_db.py
git -c commit.gpgsign=false commit -m "Tests: demo reset builds a complete locked-down schema and keeps the old chain"
```

### Task 2: Seed file

**Files:**
- Create: `supabase/seed.sql`

- [ ] **Step 1:** Content:

```sql
-- DARAJI seed: intentionally empty.
-- App tables are created per schema by daraji_admin.install_schema() when the backend starts.
-- Merchant catalogs and price history are mock JSON files in backend/src/daraji_backend (README: real vs mocked).
select 1;
```

- [ ] **Step 2:** `supabase db reset` -> no seed warning, no error.
- [ ] **Step 3:** Commit `git add supabase/seed.sql && git -c commit.gpgsign=false commit -m "DB: empty seed with the reason"`

### Task 3: Old reset schemas (housekeeping, no deletes)

- [ ] **Step 1:** List them when needed:
  `psql postgresql://postgres:postgres@127.0.0.1:54322/postgres -c "select nspname from pg_namespace where nspname like 'daraji_r%' order by 1"`
- [ ] **Step 2:** Do not drop them on hosted before the final: they hold audit history the judges may ask about. Locally, `supabase db reset` wipes everything anyway.
- [ ] **Step 3:** ClickUp D08 -> `done`.

## Self-review

- ClickUp D08: seed (Task 2, empty by decision), catalogs stay JSON (decision recorded), reset clears the current run and keeps audit (Task 1 tests 1-2), same result twice (test 3).
- Reset releases held money before switching (`released_holds`), asserted in test 2, so no hold is left in a schema nobody polls.
