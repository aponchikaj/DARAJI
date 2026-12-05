# D09 Backend DB access: robustness and performance Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The backend survives a dropped database connection, no query can hang the demo, the 2-second audit polling stays cheap on hosted Supabase, and we know (measured, not guessed) whether hosted is fast enough for the live demo.

**Architecture:** The data access module already exists (Nika): `orchestrator/pg.py` (`connect`), `orchestrator/db.py` (`DB`), `audit/log.py` (`AuditLog`), one sync psycopg 3.3.9 connection shared under an `RLock`. Kept as is (rewriting to an async pool the night before the deadline is the riskier choice; the queries are tiny). Changes: (1) session settings on connect (`statement_timeout`, `idle_in_transaction_session_timeout`, `application_name`); (2) `DB.conn` becomes a property that reopens a broken connection and hands the new one to `AuditLog`; (3) `verify_chain()` becomes incremental (verifies only rows added since the last good check, per schema) with `full=True` for the UI "verify" button; `entries()` gets `after_seq` so the UI can fetch only new rows; (4) a test that every foreign key column is indexed; (5) a benchmark script for local vs hosted.

**Tech Stack:** psycopg 3.3.9 (`Connection.broken`, `psycopg.sql`), PostgreSQL 17 (`pg_stat_statements` is installed locally), FastAPI.

**Spec:** `docs/plans/database/README.md` (F5, F6); ClickUp D09; skill notes: timeouts (`statement_timeout`, `idle_in_transaction_session_timeout`), unindexed-FK query.

## Global Constraints

- Public signatures stay: `DB(url, schema)`, `DB.conn` still usable as an attribute, `AuditLog(conn, lock)`, `verify_chain()` with no args still returns `(bool, int | None)`.
- `GET /api/audit` response keys stay (`chain_ok`, `broken_at`, `entries`); new query params are optional.
- Session settings use `set_config(...)` after connect (works on the direct connection and on the Supabase session pooler, which keeps session state; that is also why `search_path` works there).
- `pg.py`, `db.py`, `log.py`, `app.py` are Nika's files: send the diff. Frontend F12 (yours) uses the new params.
- Identifiers in SQL go through `psycopg.sql.Identifier`; values through `%s` parameters.

---

### Task 1: Session settings on connect

**Files:**
- Modify: `backend/src/daraji_backend/orchestrator/pg.py` `connect()`
- Test: `backend/tests/test_db_pg.py` (append)

**Interfaces:**
- Produces: constants `STATEMENT_TIMEOUT = "15s"`, `IDLE_TX_TIMEOUT = "30s"`, `APP_NAME = "daraji-orchestrator"` in `pg.py`.

- [ ] **Step 1: Write the failing test**

```python
def test_connection_has_timeouts_and_name(db):
    def setting(name: str) -> str:
        return db.conn.execute("SELECT current_setting(%s)", (name,)).fetchone()[0]

    assert setting("statement_timeout") == "15s"
    assert setting("idle_in_transaction_session_timeout") == "30s"
    assert setting("application_name") == "daraji-orchestrator"
```

- [ ] **Step 2: Run** `cd backend && uv run pytest tests/test_db_pg.py::test_connection_has_timeouts_and_name -v` -> FAIL (`'0' == '15s'`).

- [ ] **Step 3: Implement** in `pg.py`

```python
STATEMENT_TIMEOUT = "15s"  # nothing in DARAJI should take longer; a stuck query must not freeze the demo
IDLE_TX_TIMEOUT = "30s"
APP_NAME = "daraji-orchestrator"
```

and in `connect()`, right after `psycopg.connect(...)`:

```python
    conn.execute("SELECT set_config('statement_timeout', %s, false)", (STATEMENT_TIMEOUT,))
    conn.execute("SELECT set_config('idle_in_transaction_session_timeout', %s, false)", (IDLE_TX_TIMEOUT,))
    conn.execute("SELECT set_config('application_name', %s, false)", (APP_NAME,))
```

- [ ] **Step 4: Run** the test -> PASS. Run `uv run pytest -q` -> all green.
- [ ] **Step 5: Commit** `git -c commit.gpgsign=false commit -am "DB: statement and idle-transaction timeouts, application_name"`

### Task 2: Reconnect after a dropped connection

**Files:**
- Modify: `backend/src/daraji_backend/orchestrator/db.py` (`__init__`, new `conn` property, `close`)
- Test: `backend/tests/test_db_pg.py` (append)

**Interfaces:**
- Produces: `DB.url: str`, `DB.conn` property (reopens when `closed` or `broken`, re-applies schema, updates `DB.audit.conn`).

- [ ] **Step 1: Write the failing test**

```python
def test_db_recovers_after_connection_is_killed(pg_schema):
    url, schema = pg_schema
    d = DB(url, schema)
    mandate(d)
    pid = d.conn.execute("SELECT pg_backend_pid()").fetchone()[0]
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute("SELECT pg_terminate_backend(%s)", (pid,))
    with pytest.raises(psycopg.OperationalError):
        d.get_mandate("MND-1")  # the request that hits the dead connection fails ...
    assert d.get_mandate("MND-1").mandate_id == "MND-1"  # ... the next one reconnects
    d.audit.append(None, "system", "after_reconnect")
    assert d.audit.verify_chain() == (True, None)
    d.close()
```

- [ ] **Step 2: Run** `cd backend && uv run pytest tests/test_db_pg.py::test_db_recovers_after_connection_is_killed -v` -> FAIL on the second `get_mandate` (`OperationalError: the connection is closed`).

- [ ] **Step 3: Implement** in `db.py`

```python
class DB:
    def __init__(self, url: str, schema: str = "public"):
        self.url = url
        self.lock = threading.RLock()
        self.schema = schema
        self._conn = connect(url, schema)
        self.audit = AuditLog(self._conn, self.lock)
        self._ensure_tables()

    @property
    def conn(self) -> psycopg.Connection:
        """The shared connection, reopened on the same schema if the last one died (wifi drop, DB restart)."""
        if self._conn.closed or self._conn.broken:
            with self.lock:
                if self._conn.closed or self._conn.broken:
                    self._conn = connect(self.url, self.schema)
                    self.audit.conn = self._conn
        return self._conn

    def close(self) -> None:
        self._conn.close()
```

Add `import psycopg` at the top of `db.py`. Every other method already reads `self.conn`, so they all go through the property.

- [ ] **Step 4: Run** the test -> PASS; `uv run pytest -q` -> all green.
- [ ] **Step 5: Commit** `git -c commit.gpgsign=false commit -am "DB: reopen the connection after it drops"`

Note: `AuditLog` only learns about the new connection through `DB.conn`. If the very first call after a drop is an audit write, it fails once and the next DB call swaps the connection. The 5-second ticker makes that happen within one tick.

### Task 3: Cheap audit polling

**Files:**
- Modify: `backend/src/daraji_backend/audit/log.py` (`__init__`, `entries`, `verify_chain`)
- Modify: `backend/src/daraji_backend/orchestrator/app.py` `audit()` endpoint
- Test: `backend/tests/test_audit_pg.py` (append)

**Interfaces:**
- Produces: `AuditLog.verify_chain(full: bool = False) -> tuple[bool, int | None]`; `AuditLog.entries(order_id=None, limit=500, after_seq=0)`; `GET /api/audit?order_id=&after_seq=&full=`.

- [ ] **Step 1: Write the failing tests**

```python
def _schema(log) -> str:
    return log.conn.execute("SELECT current_schema()").fetchone()[0]


def test_incremental_verify_reads_only_new_rows(log):
    for i in range(5):
        log.append("ORD-1", "policy", "x", {"i": i})
    assert log.verify_chain() == (True, None)
    log.append("ORD-1", "policy", "x", {"i": 5})
    assert log.verify_chain() == (True, None)
    assert log._verified[_schema(log)][0] == 6


def test_full_verify_still_finds_old_tampering(log):
    for i in range(3):
        log.append("ORD-1", "policy", "x", {"i": i})
    assert log.verify_chain() == (True, None)
    log.conn.execute("ALTER TABLE audit_log DISABLE TRIGGER audit_no_update")
    log.conn.execute("""UPDATE audit_log SET detail='{"i": 9}' WHERE seq=2""")
    assert log.verify_chain(full=True) == (False, 2)


def test_entries_after_seq(log):
    for i in range(4):
        log.append("ORD-1", "policy", "x", {"i": i})
    assert [e["seq"] for e in log.entries(after_seq=2)] == [3, 4]
```

- [ ] **Step 2: Run** `cd backend && uv run pytest tests/test_audit_pg.py -k "incremental or full_verify or after_seq" -v` -> FAIL (`TypeError: ... unexpected keyword argument`, `AttributeError: _verified`).

- [ ] **Step 3: Implement** in `log.py`

In `__init__` before `self.ensure_schema()`:

```python
        self._verified: dict[str, tuple[int, str]] = {}  # schema -> (last good seq, its hash)
```

Replace the first lines of `entries()` (the row-to-dict part stays as it is):

```python
    def entries(self, order_id: str | None = None, limit: int = 500, after_seq: int = 0) -> list[dict]:
        query = "SELECT seq, ts, order_id, actor, action, detail, prev_hash, hash FROM audit_log WHERE seq > %s"
        args: tuple = (after_seq,)
        if order_id:
            query += " AND order_id = %s"
            args += (order_id,)
        query += " ORDER BY seq LIMIT %s"
        with self.lock:
            rows = self.conn.execute(query, args + (limit,)).fetchall()
```

Replace `verify_chain()`:

```python
    def verify_chain(self, full: bool = False) -> tuple[bool, int | None]:
        """(True, None) if the chain is intact, else (False, first broken seq).

        Default: checks only rows added since the last good check in this schema (cheap for 2 s polling;
        rows cannot change afterwards because of the append-only triggers). full=True re-hashes everything.
        """
        with self.lock:
            schema = self.conn.execute("SELECT current_schema()").fetchone()[0]
            start_seq, prev = (0, GENESIS) if full else self._verified.get(schema, (0, GENESIS))
            rows = self.conn.execute(
                "SELECT seq, ts, order_id, actor, action, detail, prev_hash, hash FROM audit_log "
                "WHERE seq > %s ORDER BY seq",
                (start_seq,),
            ).fetchall()
        last_seq = start_seq
        for seq, ts, order_id, actor, action, detail, prev_hash, h in rows:
            if prev_hash != prev or _entry_hash(prev, ts, order_id, actor, action, detail) != h:
                self._verified.pop(schema, None)
                return False, seq
            prev, last_seq = h, seq
        self._verified[schema] = (last_seq, prev)
        return True, None
```

- [ ] **Step 4: Endpoint** in `app.py`

```python
    @app.get("/api/audit")
    async def audit(order_id: str | None = None, after_seq: int = 0, full: bool = False):
        ok, broken = service.audit.verify_chain(full=full)
        return {"chain_ok": ok, "broken_at": broken, "entries": service.audit.entries(order_id, after_seq=after_seq)}
```

- [ ] **Step 5: Run** `uv run pytest -q` -> all green (existing tamper tests call `verify_chain()` on a fresh `AuditLog`, so they still do a full pass).
- [ ] **Step 6: Commit** `git -c commit.gpgsign=false commit -am "Audit: incremental chain check for polling, full=true on demand, after_seq paging"`
- [ ] **Step 7:** Frontend task F12 (yours): poll `/api/audit?after_seq=<last seq>`; the "verify" button calls `/api/audit?full=true`.

### Task 4: Every foreign key column is indexed

**Files:**
- Test: `backend/tests/test_schema_install.py` (append)

- [ ] **Step 1: Write the test** (the postgres-patterns "unindexed foreign keys" query, limited to the test schema)

```python
def test_every_foreign_key_column_is_indexed(pg_schema):
    url, schema = pg_schema
    d = DB(url, schema)
    missing = d.conn.execute(
        """
        SELECT c.conrelid::regclass::text, a.attname
        FROM pg_constraint c
        JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY (c.conkey)
        WHERE c.contype = 'f' AND c.connamespace = %s::regnamespace
          AND NOT EXISTS (
            SELECT 1 FROM pg_index i WHERE i.indrelid = c.conrelid AND i.indkey[0] = a.attnum
          )
        """,
        (schema,),
    ).fetchall()
    assert missing == []
    d.close()
```

- [ ] **Step 2: Run** -> PASS after D03 (`orders_mandate`, `photos_order` lead with the FK column). Commit `git -c commit.gpgsign=false commit -am "Test: every FK column has an index"`.

### Task 5: Measure local vs hosted

**Files:**
- Create: `backend/scripts/db_bench.py`

- [ ] **Step 1: Write the script**

```python
# backend/scripts/db_bench.py
"""Time the real write path (save order + audit entry in one transaction) and the polling reads.

Run: uv run python -m scripts.db_bench            (uses DATABASE_URL from backend/.env.local)
Creates schema bench_<hex>, drops it at the end. Prints p50/p95 in ms.
"""

from __future__ import annotations

import statistics
import time
import uuid
from datetime import UTC, date, datetime

from psycopg import sql

from daraji_backend.config import settings
from daraji_backend.contracts import CheckoutClaims, CheckoutItem, MandateTerms, OpenMandate, Order
from daraji_backend.contracts import OrderState as S
from daraji_backend.orchestrator.db import DB
from scripts.check_db import redact

N = 30


def timed(fn) -> list[float]:
    out = []
    for _ in range(N):
        t = time.perf_counter()
        fn()
        out.append((time.perf_counter() - t) * 1000)
    return out


def report(name: str, ms: list[float]) -> None:
    p95 = sorted(ms)[int(len(ms) * 0.95) - 1]
    print(f"{name:<34} p50 {statistics.median(ms):7.1f} ms   p95 {p95:7.1f} ms")


def main() -> None:
    schema = f"bench_{uuid.uuid4().hex[:8]}"
    print(f"{redact(settings.DATABASE_URL)}  schema {schema}")
    db = DB(settings.DATABASE_URL, schema)
    now = datetime.now(UTC)
    try:
        db.save_mandate(
            OpenMandate(
                mandate_id="MND-1",
                status="active",
                created_at=now,
                terms=MandateTerms(max_amount=300, deadline=date(2026, 12, 11)),
            )
        )
        claims = CheckoutClaims(
            checkout_id="CO-1",
            merchant_id="merchant_a",
            reservation_id="R-1",
            total=129.0,
            delivery_by=date(2026, 12, 7),
            items=[CheckoutItem(product_id="A-101", name="x", category="headphones", unit_price=129.0)],
        )
        order = Order(
            order_id="ORD-1",
            mandate_id="MND-1",
            state=S.HELD,
            merchant_id="merchant_a",
            checkout_id="CO-1",
            checkout_jwt="jwt",
            checkout=claims,
            total=129.0,
            created_at=now,
            updated_at=now,
        )
        db.save_order(order)

        def write():
            with db.transaction():  # D04
                db.save_order(order)
                db.audit.append("ORD-1", "bench", "state", {"to": "HELD"})

        report("write: save_order + audit (1 tx)", timed(write))
        report("read: get_order", timed(lambda: db.get_order("ORD-1")))
        report("read: list_orders(HELD) (ticker)", timed(lambda: db.list_orders({S.HELD})))
        report("poll: verify_chain() incremental", timed(db.audit.verify_chain))
        report("poll: entries(after_seq=last)", timed(lambda: db.audit.entries(after_seq=N)))
    finally:
        db.conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
        db.close()


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Run on local** `cd backend && uv run python -m scripts.db_bench` -> every p50 under ~5 ms.
- [ ] **Step 3: Run on hosted** (switch `DATABASE_URL`, D01 Task 3), then switch back. Paste both tables into ClickUp D09.
- [ ] **Step 4: Decide** (write the decision into ClickUp D09 and D11):
  - write p50 < 150 ms and poll p50 < 80 ms -> demo on hosted is fine.
  - otherwise -> live demo on local Supabase, hosted stays as the "real cloud" proof and backup (D11).
- [ ] **Step 5: Commit** `git add backend/scripts/db_bench.py && git -c commit.gpgsign=false commit -m "DB: benchmark script for the write and polling paths"`

### Task 6: Look at the real query mix once

- [ ] **Step 1:** Local: `psql postgresql://postgres:postgres@127.0.0.1:54322/postgres -c "select pg_stat_statements_reset();"`, run `cd backend && ./smoke.sh`, then in `psql`:

```sql
select calls, round(mean_exec_time::numeric, 2) as mean_ms, left(query, 90) as query
from pg_stat_statements
where query ilike '%orders%' or query ilike '%audit_log%' or query ilike '%photos%'
order by total_exec_time desc
limit 15;
```

- [ ] **Step 2:** Expected: everything under 1 ms mean. Anything above 5 ms: run `EXPLAIN (ANALYZE, BUFFERS)` on it and add an index in a new migration step (next free number 50). Record the result in ClickUp D09 -> `done`.

## Self-review

- F6 (timeouts, reconnect): Tasks 1-2. F5 (polling cost): Task 3. Indexes: Task 4 + Task 6 check. Measurement before optimizing further: Task 5.
- Not done on purpose: async driver / connection pool (risky rewrite before the deadline; one connection under a lock is enough for one demo user). Write that in README "known limits" (D11).
- ClickUp D09 asked for "statement_cache_size=0 with asyncpg": not applicable, the code uses psycopg with `prepare_threshold=None` and refuses the transaction pooler.
- `bench` schemas are created through `install_schema` too, so they also get RLS and are dropped at the end.
