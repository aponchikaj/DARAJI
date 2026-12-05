# D04 Audit log: chain link in the database + atomic state/audit writes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every state change and its audit entry commit together, and Postgres itself refuses an audit row that does not link to the previous one.

**Architecture:** Most of the audit log already exists and is tested (Nika, `audit/log.py`): append-only triggers, SHA-256 chain computed in Python, appends serialized by `pg_advisory_xact_lock`, `verify_chain()`, demo reset anchoring. D03 moved its DDL into migration step 20. D04 adds (1) migration step 25: a `BEFORE INSERT` trigger checking `prev_hash` = newest `hash` (or 64 zeros on an empty table), so a forged insert through any other connection fails even if it computes a hash; (2) `DB.transaction()` and its use in `service._move()` and the three other "save order, then audit" pairs (finding F3).

**Tech Stack:** PostgreSQL 17 PL/pgSQL, psycopg 3 nested transactions (savepoints), pytest-asyncio (`asyncio_mode = "auto"`).

**Spec:** `docs/plans/database/README.md` (F3, target design 4-5); `CLAUDE.md` "Audit log is a Postgres table, append-only, SHA-256 hash chain; every decision ... is logged. No update/delete paths."

## Global Constraints

- Hash input and stored format do not change (`_entry_hash` in `audit/log.py`): existing chains stay verifiable.
- Never cut (CLAUDE.md): audit log independence and completeness.
- Requires D03 merged (step registry, `install_schema`).
- `service.py` is Nika's file: send him the diff.
- The step 25 SQL below was run on local Postgres 17.11 (rolled back) on 2026-12-05: correct link accepted, wrong link rejected with `check_violation`; a schema installed before this migration picked the step up through `upgrade_all()`.

---

### Task 1: Migration step 25 (chain link trigger)

**Files:**
- Create: `supabase/migrations/<timestamp>_audit_chain_link.sql` via `supabase migration new audit_chain_link`
- Test: `backend/tests/test_audit_pg.py` (append)

**Interfaces:**
- Consumes: `daraji_admin.schema_steps`, `daraji_admin.upgrade_all()` (D03).
- Produces: trigger `audit_chain_link` and function `<schema>.audit_log_chain_link()` in every app schema.

- [ ] **Step 1: Write the failing test** (append to `backend/tests/test_audit_pg.py`)

```python
def test_insert_with_wrong_prev_hash_is_refused_by_database(log):
    log.append("ORD-1", "policy", "x")
    with pytest.raises(psycopg.errors.CheckViolation, match="does not link"):
        log.conn.execute(
            "INSERT INTO audit_log (ts, order_id, actor, action, detail, prev_hash, hash) "
            "VALUES ('t', 'ORD-1', 'attacker', 'forged', '{}', %s, %s)",
            ("0" * 64, "f" * 64),
        )
    assert len(log.entries()) == 1 and log.verify_chain() == (True, None)


def test_first_entry_must_start_from_genesis(log):
    with pytest.raises(psycopg.errors.CheckViolation):
        log.conn.execute(
            "INSERT INTO audit_log (ts, order_id, actor, action, detail, prev_hash, hash) "
            "VALUES ('t', NULL, 'a', 'x', '{}', %s, %s)",
            ("1" * 64, "2" * 64),
        )
```

- [ ] **Step 2: Run to verify it fails**

Run: `cd backend && uv run pytest tests/test_audit_pg.py -k "prev_hash or genesis" -v`
Expected: FAIL with `DID NOT RAISE <class 'psycopg.errors.CheckViolation'>`

- [ ] **Step 3: Write the migration** (`supabase migration new audit_chain_link`, paste exactly)

```sql
-- D04: an audit row must link to the last row (prev_hash = hash of the newest entry, or 64 zeros when empty).
insert into daraji_admin.schema_steps (step_no, name, ddl) values
(25, 'audit_chain_link', $ddl$
create or replace function %1$I.audit_log_chain_link() returns trigger
language plpgsql as $fn$
declare
    last_hash text;
begin
    select a.hash into last_hash from %1$I.audit_log a order by a.seq desc limit 1;
    if new.prev_hash is distinct from coalesce(last_hash, repeat('0', 64)) then
        raise exception 'audit_log: prev_hash does not link to the last entry'
            using errcode = 'check_violation';
    end if;
    return new;
end
$fn$;
create or replace trigger audit_chain_link before insert on %1$I.audit_log
    for each row execute function %1$I.audit_log_chain_link();
$ddl$)
on conflict (step_no) do nothing;

select daraji_admin.upgrade_all();
```

- [ ] **Step 4: Apply and run**

Run: `supabase db reset && cd backend && uv run pytest tests/test_audit_pg.py -v`
Expected: all audit tests pass, including `test_concurrent_writers_keep_chain` (the app holds the advisory lock, so the trigger always sees the true last row) and the two tamper tests (they disable only `audit_no_update`).

- [ ] **Step 5: Commit**

```bash
git add supabase/migrations/ backend/tests/test_audit_pg.py
git -c commit.gpgsign=false commit -m "DB: audit rows must link to the newest entry (trigger, step 25)"
```

### Task 2: `DB.transaction()`

**Files:**
- Modify: `backend/src/daraji_backend/orchestrator/db.py`
- Test: `backend/tests/test_db_pg.py` (append)

**Interfaces:**
- Produces: `DB.transaction()` context manager: holds `DB.lock` and one Postgres transaction; nested `conn.transaction()` blocks inside (e.g. `AuditLog.append`) become savepoints.

- [ ] **Step 1: Write the failing test**

```python
def test_transaction_rolls_back_order_and_audit_together(db):
    mandate(db)
    db.save_order(order())
    with pytest.raises(RuntimeError):
        with db.transaction():
            o = db.get_order("ORD-1")
            o.state = S.CAPTURED
            db.save_order(o)
            db.audit.append("ORD-1", "policy", "state", {"to": "CAPTURED"})
            raise RuntimeError("crash before commit")
    assert db.get_order("ORD-1").state == S.HELD
    assert db.audit.entries("ORD-1") == []
```

- [ ] **Step 2: Run to verify it fails**

Run: `cd backend && uv run pytest tests/test_db_pg.py::test_transaction_rolls_back_order_and_audit_together -v`
Expected: FAIL with `AttributeError: 'DB' object has no attribute 'transaction'`

- [ ] **Step 3: Implement** (in `db.py`: `from contextlib import contextmanager` at the top, method on `DB` after `close()`)

```python
    @contextmanager
    def transaction(self):
        """One commit for several writes, e.g. a state change and its audit entry."""
        with self.lock, self.conn.transaction():
            yield
```

- [ ] **Step 4: Run** the test again -> PASS.
- [ ] **Step 5: Commit** `git -c commit.gpgsign=false commit -am "DB: transaction() for writes that must commit together"`

### Task 3: Use it wherever an order save and its audit entry belong together

**Files:**
- Modify: `backend/src/daraji_backend/orchestrator/service.py` `_move()` (lines ~100-104), `confirm_order` block (~266-267), `sync_delivery` (~283-284), verdict save (~385-386)
- Test: `backend/tests/test_db_atomic.py`

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_db_atomic.py
"""D04: a state change is never committed without its audit entry."""

from __future__ import annotations

import pytest

from daraji_backend.contracts import OrderState as S


async def test_state_change_rolls_back_when_audit_write_fails(h, monkeypatch):
    order = await h.held()
    assert order.state == S.HELD

    def audit_down(*_a, **_k):
        raise RuntimeError("audit down")

    monkeypatch.setattr(h.service.audit, "append", audit_down)
    with pytest.raises(RuntimeError, match="audit down"):
        h.service._move(order, S.INSPECTING, "test", "photo uploaded")
    assert h.service.db.get_order(order.order_id).state == S.HELD
```

- [ ] **Step 2: Run to verify it fails**

Run: `cd backend && uv run pytest tests/test_db_atomic.py -v`
Expected: FAIL: `assert <OrderState.INSPECTING> == <OrderState.HELD>` (save committed before the audit failed).

- [ ] **Step 3: Implement `_move`**

```python
    def _move(self, order: Order, new: S, actor: str, reason: str = "") -> None:
        old = order.state
        state.transition(order, new, reason)
        with self.db.transaction():
            self.db.save_order(order)
            self.audit.append(order.order_id, actor, "state", {"from": old.value, "to": new.value, "reason": reason})
```

- [ ] **Step 4: Same pattern for the three pairs**

```python
            with self.db.transaction():
                self.db.save_order(order)
                self.audit.append(order.order_id, order.merchant_id, "order_confirmed", res)
```

```python
            with self.db.transaction():
                self.db.save_order(order)
                self.audit.append(order.order_id, order.merchant_id, "delivered", res)
```

```python
            with self.db.transaction():
                self.db.save_order(order)
                self.audit.append(order.order_id, "inspector", "verdict", verdict.model_dump())
```

Leave the other `save_order` calls alone: they change data without a paired audit write.

- [ ] **Step 5: Run everything**

Run: `cd backend && uv run pytest -q && uv run ruff check . && uv run ruff format --check .`
Expected: all green.

- [ ] **Step 6: Commit**

```bash
git add backend/src/daraji_backend/orchestrator/service.py backend/tests/test_db_atomic.py
git -c commit.gpgsign=false commit -m "DB: state changes and their audit entries commit in one transaction"
```

- [ ] **Step 7:** ClickUp D04 -> `review`, tag Nika (service.py change).

## Self-review

- F3 fixed for all four save+audit pairs found by `rg -n "save_order" -A1 service.py`.
- If `_move` raises after `state.transition()` mutated the in-memory `order`, the object is stale; callers already reload orders per request (`self._order(order_id)`), so nothing reuses it.
- ClickUp D04 asked for a SQL `verify_audit_chain()`: not needed, `AuditLog.verify_chain()` + `GET /api/audit` already do it, and D09 makes polling cheap. Demo reset keeps old rows (tested in D08).
