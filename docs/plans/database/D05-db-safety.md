# D05 Database backstops: transitions, one active payment, valid amounts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Postgres rejects writes that break the order rules even if Python code has a bug: illegal state jumps, a second active payment on one mandate (P10), a second open checkout on one mandate (AP2), confirmed amount above the total.

**Architecture:** Migration adds `daraji_admin.order_transitions` (a copy of `state.TRANSITIONS`, kept equal by a test), a shared trigger function `daraji_admin.check_order_transition()`, and step 30 per schema: trigger `orders_transition` (`BEFORE UPDATE OF state`), partial unique indexes `orders_one_active_payment` and `orders_one_open_checkout`, check `orders_amounts_valid`. Violations raise SQLSTATE `23514` (`check_violation`) or `23505` (`unique_violation`), so psycopg raises `CheckViolation` / `UniqueViolation`. Same-state upserts (`save_order` without a state change) pass untouched. `pay_id UNIQUE` (callback idempotency, T10) already exists from D03.

**Tech Stack:** PostgreSQL 17 triggers and partial unique indexes, pytest.

**Spec:** `docs/plans/database/README.md` (F4); `CLAUDE.md` order state table and P10; `backend/src/daraji_backend/orchestrator/state.py` `TRANSITIONS`; `service.py` `ACTIVE_PAYMENT_STATES = {PAYMENT_CREATED, HELD, INSPECTING, HUMAN_REVIEW}`.

## Global Constraints

- Python stays the first line of defense; the database is the backstop. Do not remove any Python check.
- Every state change in the code goes through `state.transition()` (checked: `rg -n "transition\(" src` shows only `service._move`), so the trigger cannot reject a valid flow.
- Requires D03 (step registry). Step number 30.
- SQL below run on local Postgres 17.11 (rolled back) on 2026-12-05: HELD->INSPECTING allowed; INSPECTING->MANDATE_SET rejected; unknown state rejected by the CHECK; second HELD order on one mandate rejected by `orders_one_active_payment`; `confirmed_amount` 500 > total 129 rejected.

---

### Task 1: Tests first

**Files:**
- Create: `backend/tests/test_db_guards.py`
- Modify: `backend/tests/test_db_pg.py` `test_photos` (it saves two HELD orders on one mandate: now illegal)

**Interfaces:**
- Consumes: helpers `mandate(db, mid)` and `order(oid, state, pay_id, mandate_id)` from `tests/test_db_pg.py`, fixture `db`.

- [ ] **Step 1: Write the tests**

```python
# backend/tests/test_db_guards.py
"""D05: the database refuses order writes that break the rules, even if Python has a bug."""

from __future__ import annotations

import psycopg
import pytest

from daraji_backend.contracts import OrderState as S
from daraji_backend.orchestrator.state import TRANSITIONS
from tests.test_db_pg import db, mandate, order  # noqa: F401  (db is a fixture)


def test_allowed_transition_passes(db):
    mandate(db)
    o = order(state=S.HELD)
    db.save_order(o)
    o.state = S.INSPECTING
    db.save_order(o)
    assert db.get_order("ORD-1").state == S.INSPECTING


def test_illegal_transition_is_refused(db):
    mandate(db)
    o = order(state=S.CAPTURED)
    db.save_order(o)
    o.state = S.HELD  # money already captured: cannot go back to held
    with pytest.raises(psycopg.errors.CheckViolation, match="not an allowed transition"):
        db.save_order(o)


def test_same_state_upsert_is_fine(db):
    mandate(db)
    o = order(state=S.HELD)
    db.save_order(o)
    o.warning = "TBC completion failed"
    db.save_order(o)
    assert db.get_order("ORD-1").warning == "TBC completion failed"


def test_one_active_payment_per_mandate(db):
    mandate(db)
    db.save_order(order("ORD-1", S.HELD, "p1"))
    with pytest.raises(psycopg.errors.UniqueViolation, match="orders_one_active_payment"):
        db.save_order(order("ORD-2", S.PAYMENT_CREATED, "p2"))


def test_finished_orders_do_not_block_a_new_payment(db):
    mandate(db)
    db.save_order(order("ORD-1", S.CAPTURED, "p1"))
    db.save_order(order("ORD-2", S.HELD, "p2"))  # no error


def test_one_open_checkout_per_mandate(db):
    mandate(db)
    db.save_order(order("ORD-1", S.CHECKOUT_READY, None))
    with pytest.raises(psycopg.errors.UniqueViolation, match="orders_one_open_checkout"):
        db.save_order(order("ORD-2", S.APPROVAL_PENDING, None))


def test_confirmed_amount_cannot_exceed_total(db):
    mandate(db)
    o = order()
    o.confirmed_amount = o.total + 1
    with pytest.raises(psycopg.errors.CheckViolation, match="orders_amounts_valid"):
        db.save_order(o)


def test_database_transitions_equal_python(db):
    rows = db.conn.execute("SELECT from_state, to_state FROM daraji_admin.order_transitions").fetchall()
    in_db = {(f, t) for f, t in rows}
    in_python = {(f.value, t.value) for f, targets in TRANSITIONS.items() for t in targets}
    assert in_db == in_python
```

- [ ] **Step 2: Fix `test_photos` in `test_db_pg.py`** (two active orders on one mandate is now refused; give the second order its own mandate)

```python
def test_photos(db):
    mandate(db)
    mandate(db, "MND-2")
    db.save_order(order("ORD-1", pay_id="p1"))
    db.save_order(order("ORD-2", pay_id="p2", mandate_id="MND-2"))
    db.add_photo("ORD-1", "abc", "/p/1.jpg", NOW.isoformat())
    db.add_photo("ORD-2", "abc", "/p/2.jpg", NOW.isoformat())
    db.add_photo("ORD-2", "def", "/p/3.jpg", NOW.isoformat())
    assert sorted(db.photo_orders("abc")) == ["ORD-1", "ORD-2"]
    assert [p["sha256"] for p in db.photos("ORD-2")] == ["abc", "def"]
```

`test_pay_id_unique` keeps passing: it expects `UniqueViolation`, and both `pay_id` and the new index raise that.

- [ ] **Step 3: Run to verify the new tests fail**

Run: `cd backend && uv run pytest tests/test_db_guards.py -v`
Expected: `test_allowed_transition_passes`, `test_same_state_upsert_is_fine`, `test_finished_orders_do_not_block_a_new_payment` PASS; the other five FAIL (`DID NOT RAISE`, and `relation "daraji_admin.order_transitions" does not exist`).

### Task 2: Migration

**Files:**
- Create: `supabase/migrations/<timestamp>_order_guards.sql` via `supabase migration new order_guards`

**Interfaces:**
- Produces: `daraji_admin.order_transitions(from_state, to_state)`, `daraji_admin.check_order_transition()`, per schema: trigger `orders_transition`, indexes `orders_one_active_payment`, `orders_one_open_checkout`, check `orders_amounts_valid`.

- [ ] **Step 1: Paste exactly**

```sql
-- D05: database backstops for rules that live in Python (state.TRANSITIONS, P10, one open checkout).
create table if not exists daraji_admin.order_transitions (
    from_state text not null,
    to_state text not null,
    primary key (from_state, to_state)
);

-- Mirror of backend/src/daraji_backend/orchestrator/state.py TRANSITIONS (a test keeps them equal).
insert into daraji_admin.order_transitions (from_state, to_state) values
    ('MANDATE_SET', 'CHECKOUT_READY'),
    ('CHECKOUT_READY', 'APPROVAL_PENDING'), ('CHECKOUT_READY', 'PAYMENT_CREATED'), ('CHECKOUT_READY', 'DENIED'),
    ('APPROVAL_PENDING', 'PAYMENT_CREATED'), ('APPROVAL_PENDING', 'DENIED'),
    ('PAYMENT_CREATED', 'HELD'), ('PAYMENT_CREATED', 'PAYMENT_FAILED'),
    ('HELD', 'INSPECTING'), ('HELD', 'CAPTURED'), ('HELD', 'RELEASED'),
    ('INSPECTING', 'CAPTURED'), ('INSPECTING', 'PARTIAL_CAPTURED'), ('INSPECTING', 'RELEASED'), ('INSPECTING', 'HUMAN_REVIEW'),
    ('HUMAN_REVIEW', 'CAPTURED'), ('HUMAN_REVIEW', 'PARTIAL_CAPTURED'), ('HUMAN_REVIEW', 'RELEASED'),
    ('PAYMENT_FAILED', 'CHECKOUT_READY'),
    ('DENIED', 'MANDATE_SET')
on conflict do nothing;

create or replace function daraji_admin.check_order_transition() returns trigger
language plpgsql as $$
begin
    if new.state = old.state then
        return new;
    end if;
    if exists (
        select 1 from daraji_admin.order_transitions t where t.from_state = old.state and t.to_state = new.state
    ) then
        return new;
    end if;
    if not exists (
        select 1 from daraji_admin.order_transitions t where new.state in (t.from_state, t.to_state)
    ) then
        return new;  -- unknown state: the orders.state CHECK constraint reports it
    end if;
    raise exception 'order %: % -> % is not an allowed transition', new.order_id, old.state, new.state
        using errcode = 'check_violation';
end
$$;
revoke all on function daraji_admin.check_order_transition() from public;

insert into daraji_admin.schema_steps (step_no, name, ddl) values
(30, 'order_guards', $ddl$
create or replace trigger orders_transition before update of state on %1$I.orders
    for each row execute function daraji_admin.check_order_transition();
-- P10: at most one order per mandate holds or is creating a payment (service.ACTIVE_PAYMENT_STATES)
create unique index if not exists orders_one_active_payment on %1$I.orders (mandate_id)
    where state in ('PAYMENT_CREATED', 'HELD', 'INSPECTING', 'HUMAN_REVIEW');
-- AP2: one checkout per mandate waiting for a decision
create unique index if not exists orders_one_open_checkout on %1$I.orders (mandate_id)
    where state in ('CHECKOUT_READY', 'APPROVAL_PENDING');
alter table %1$I.orders add constraint orders_amounts_valid check (
    (data ->> 'total')::numeric > 0
    and ((data ->> 'confirmed_amount') is null or (data ->> 'confirmed_amount')::numeric <= (data ->> 'total')::numeric)
);
$ddl$)
on conflict (step_no) do nothing;

select daraji_admin.upgrade_all();
```

- [ ] **Step 2: Apply and run the guard tests**

Run: `supabase db reset && cd backend && uv run pytest tests/test_db_guards.py tests/test_db_pg.py -v`
Expected: all pass.

- [ ] **Step 3: Run the full suite (scenarios T1-T12 exercise every real transition)**

Run: `cd backend && uv run pytest -q`
Expected: all green. A failure here with `not an allowed transition` or `orders_one_*` means a real flow breaks a rule: stop, copy the test name and error to Nika, do not widen the rule without agreeing.

- [ ] **Step 4: Commit**

```bash
git add supabase/migrations/ backend/tests/test_db_guards.py backend/tests/test_db_pg.py
git -c commit.gpgsign=false commit -m "DB: transition trigger, one active payment and one open checkout per mandate, amount checks"
```

### Task 3: Keep the two copies of the transition table equal

- [ ] **Step 1:** Add one line to the docstring of `TRANSITIONS` in `state.py`: `# Mirrored in supabase/migrations/*_order_guards.sql (daraji_admin.order_transitions); tests/test_db_guards.py keeps them equal.`
- [ ] **Step 2:** Commit `git -c commit.gpgsign=false commit -am "state.py: note the database copy of TRANSITIONS"`
- [ ] **Step 3:** ClickUp D05 -> `review`, tag Nika. If `TRANSITIONS` ever changes, the fix is a new migration inserting/deleting rows in `daraji_admin.order_transitions`.

## Self-review

- ClickUp D05 items: transition trigger (Task 2), `tbc_pay_id` unique (exists, D03), one active payment per mandate (index), `confirmed_amount <= amount` (check). Added: one open checkout per mandate (mirrors the AP2 rule in `request_purchase`).
- Importing fixtures from `tests.test_db_pg` keeps one definition of `mandate()`/`order()`; `db` is re-exported as a fixture by the import.
