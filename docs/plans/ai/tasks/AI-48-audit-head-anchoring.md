# AI-48 Audit chain head anchoring and signed checkpoints Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A hash chain proves order, not that the tail was not cut off. Add periodic signed checkpoints of the chain head, put the head into the evidence bundle, and detect truncation: with the newest rows deleted the chain is still internally consistent, but an anchor says "entry N with hash H existed". Test AUD-01 from the threat table passes.

**Architecture:** `audit/log.py:AuditLog` keeps the chain in Postgres `audit_log` (append-only triggers from step 20, `audit_append()` SQL function from step 50, `verify_chain()` re-hashes rows in Python). It cannot see a missing tail: `verify_chain` starts from the last verified seq and only checks rows that exist. New pieces:

1. Migration `supabase/migrations/20261206110000_audit_checkpoint.sql`, schema step **130** (steps in use: 10, 20, 25, 30, 40, 50, 60, 70 = `llm_calls`; AI-20 and AI-59 plan 80; AI-33 plans 110, AI-35 plans 120; re-check with `rg -n "^\([0-9]+," supabase/migrations`): table `audit_checkpoint(seq bigint primary key, head_hash text check (head_hash ~ '^[0-9a-f]{64}$'), ts text, token text)`, append-only trigger functions with an inline pinned `search_path` (pattern of step 60), `create or replace trigger` for update/delete and truncate (same as step 20), RLS enabled, revoke from `anon` and `authenticated` (lockdown step 40 pattern).
2. `AuditLog.checkpoint() -> dict`: read the head (`SELECT seq, hash FROM audit_log ORDER BY seq DESC LIMIT 1`), sign `mandates.sign("payments", {"type": "audit_checkpoint", "schema": self.schema, "seq": seq, "head_hash": hash})` (the adapter key; `ap2/keys.py` `KEY_NAMES` includes `payments`), insert with `on conflict (seq) do nothing`. `AuditLog.verify_anchors(limit=50) -> tuple[bool, str | None]`: for each of the latest `limit` checkpoints verify the token (signer `payments`, `type`, same `seq` and `head_hash` as the row), then require an `audit_log` row at that `seq` with the same hash; a missing row means "tail truncated", a different hash means "history rewritten".
3. Scheduling: `Daraji.tick` (`orchestrator/service.py`, the existing periodic worker driven by the lifespan ticker in `orchestrator/app.py`) calls a small `maybe_checkpoint()` every `AUDIT_CHECKPOINT_EVERY_S` seconds (default 60; `0` disables) and only when the head moved since the last checkpoint. `Daraji.demo_reset` calls `checkpoint()` before `switch_schema(...)` so the old chain's tail is anchored.
4. Bundle: `ap2/bundle.py:build_bundle(...)` gains `audit_head: {"seq", "hash", "checkpoint"}` (head at build time plus the newest checkpoint token); `verify_bundle` checks the token signature, that `checkpoint.seq`/`head_hash` match each other, and that no bundled entry has a seq above the head. A clean bundle still verifies to exactly `{"ok": True, "problems": []}` (T1 asserts that equality), so new checks only add problems.
5. API: `/api/health` gets `audit_anchor_ok` (cheap: latest checkpoint only); new `GET /api/audit/head` returns `{seq, hash, checkpoint, anchors_ok, problem}` so a human can copy the head hash to somewhere the system cannot rewrite (README, a slide, a git commit message).

Honest limit, to state in the README: the checkpoint key lives on the same machine (`KEY_DIR`). An attacker with database access but without the key cannot forge or move a checkpoint; an attacker with both can. External publication of the head (point 5) is the real anchor.

**Tech Stack:** Postgres triggers, psycopg 3, PyJWT ES256 via `ap2/mandates.py`, pytest (`pg_schema` fixture), FastAPI.

**Spec:** `TASKS.md` AI-48; research doc section 6 item 6 and threat-table AUD-01.

## Global Constraints

- Schema only via `supabase/migrations/*.sql` registered in `daraji_admin.schema_steps`; RLS on, no `anon`/`authenticated` grants; the app calls `install_schema()` only.
- The audit log stays append-only and hash-chained; nothing here updates or deletes audit rows. Checkpoints are append-only as well.
- Never log secrets; checkpoint tokens contain only schema name, seq and hash.
- `contracts.py` unchanged (the bundle is a plain dict, the Zod `EvidenceBundle` object strips unknown keys; adding the key to the Zod schema is optional follow-up).
- Existing verification shape for clean data unchanged (T1 equality assertion); `test_schema_install.py` `TABLES` and `test_db_security.py` `APP_TABLES` gain `"audit_checkpoint"` (they also contain `llm_calls` already).

## Interfaces

- Produces: `AuditLog.checkpoint() -> dict` (`seq`, `head_hash`, `ts`, `token`), `AuditLog.verify_anchors(limit: int = 50) -> tuple[bool, str | None]`, `AuditLog.head() -> tuple[int, str]`, `Daraji.maybe_checkpoint()`, setting `AUDIT_CHECKPOINT_EVERY_S`, endpoint `GET /api/audit/head`, bundle key `audit_head`.
- Consumes: `mandates.sign`, `mandates.verify(token, "payments", verify_exp=False)`, `AuditLog.append`.

---

### Task 1: Migration and checkpoint API (AUD-01)

**Files:** Create `supabase/migrations/20261206110000_audit_checkpoint.sql`, `backend/tests/test_audit_anchor.py`; Modify `backend/src/daraji_backend/audit/log.py`, `backend/tests/test_schema_install.py`, `backend/tests/test_db_security.py`

- [ ] **Step 1: Failing tests** (fixture copied from `tests/test_audit_pg.py`)

```python
import threading

import psycopg
import pytest

from daraji_backend.ap2 import mandates
from daraji_backend.audit.log import AuditLog
from daraji_backend.orchestrator.pg import connect


@pytest.fixture
def log(pg_schema):
    url, schema = pg_schema
    conn = connect(url, schema)
    yield AuditLog(conn, threading.RLock())
    conn.close()


def fill(log, n):
    for i in range(n):
        log.append("ORD-1", "policy", "x", {"i": i})


def test_checkpoint_is_signed_and_anchors_the_head(log):
    fill(log, 3)
    cp = log.checkpoint()
    assert cp["seq"] == 3 and cp["head_hash"] == log.entries()[-1]["hash"]
    claims = mandates.verify(cp["token"], "payments")
    assert claims["type"] == "audit_checkpoint" and claims["seq"] == 3
    assert log.verify_anchors() == (True, None)


def test_aud01_truncated_tail_passes_the_chain_check_but_not_the_anchor(log):
    fill(log, 5)
    log.checkpoint()
    log.conn.execute("ALTER TABLE audit_log DISABLE TRIGGER audit_no_update")  # attacker with DB rights
    log.conn.execute("DELETE FROM audit_log WHERE seq > 3")
    assert log.verify_chain(full=True) == (True, None)  # a shorter chain is still a chain
    ok, problem = log.verify_anchors()
    assert not ok and "truncated" in problem


def test_checkpoint_forged_with_another_key_is_rejected(log):
    fill(log, 2)
    head_seq, head_hash = log.head()
    fake = mandates.sign("agent", {"type": "audit_checkpoint", "schema": log.schema, "seq": head_seq, "head_hash": head_hash})
    log.conn.execute("INSERT INTO audit_checkpoint (seq, head_hash, ts, token) VALUES (%s, %s, 'now', %s)", (head_seq, head_hash, fake))
    ok, problem = log.verify_anchors()
    assert not ok and "signature" in problem


@pytest.mark.parametrize("sql", ["UPDATE audit_checkpoint SET ts='x'", "DELETE FROM audit_checkpoint", "TRUNCATE audit_checkpoint"])
def test_checkpoints_are_append_only(log, sql):
    fill(log, 1)
    log.checkpoint()
    with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
        log.conn.execute(sql)


def test_checkpoint_is_idempotent_per_seq(log):
    fill(log, 2)
    a, b = log.checkpoint(), log.checkpoint()
    assert a["seq"] == b["seq"]
    assert log.conn.execute("SELECT count(*) FROM audit_checkpoint").fetchone()[0] == 1
```

- [ ] **Step 2:** `cd backend && uv run pytest tests/test_audit_anchor.py -q` -> FAIL (no `checkpoint`, no table).
- [ ] **Step 3: Implement** the migration (write `(130, 'audit_checkpoint', $ddl$ ... $ddl$) on conflict (step_no) do nothing; select daraji_admin.upgrade_all();`), the three `AuditLog` methods (hold `self.lock` around statements, same as `append`; `checkpoint()` returns the existing row when the seq is already anchored), and update the two table-set constants.
- [ ] **Step 4:** `supabase db reset`, tests PASS, then `uv run pytest tests/test_audit_pg.py tests/test_schema_install.py tests/test_db_security.py -q`. **Step 5:** commit `git -c commit.gpgsign=false commit -m "AI-48: signed audit checkpoints and anchor verification (AUD-01)"`.

### Task 2: Scheduling, health, bundle

**Files:** Modify `backend/src/daraji_backend/orchestrator/service.py` (`tick`, `demo_reset`, `evidence_bundle`), `orchestrator/app.py`, `ap2/bundle.py`, `config.py`, `backend/.env.example`; Create `backend/tests/test_audit_anchor_service.py`

- [ ] **Step 1: Failing tests** (harness `h`)

```python
from daraji_backend.ap2.bundle import verify_bundle


async def test_bundle_carries_head_and_checkpoint_and_still_verifies_clean(h):
    order = await h.held()
    h.service.audit.checkpoint()
    b = h.service.evidence_bundle(order.order_id)
    assert b["audit_head"]["seq"] >= 1 and b["audit_head"]["checkpoint"]
    assert verify_bundle(b) == {"ok": True, "problems": []}


async def test_bundle_with_entry_beyond_the_anchored_head_fails(h):
    order = await h.held()
    h.service.audit.checkpoint()
    b = h.service.evidence_bundle(order.order_id)
    b["audit_head"]["seq"] -= 1  # claim a shorter chain than the entries show
    assert "audit_head" in " ".join(verify_bundle(b)["problems"])


async def test_tick_checkpoints_only_when_the_head_moved(h):
    h.service.s.AUDIT_CHECKPOINT_EVERY_S = 0.001

    def count():
        return h.service.db.conn.execute("SELECT count(*) FROM audit_checkpoint").fetchone()[0]

    h.service.audit.append(None, "t", "x")
    await h.service.tick()
    assert count() == 1
    await h.service.tick()
    assert count() == 1  # head did not move (checkpoints are not audited, so they do not move it)
    h.service.audit.append(None, "t", "y")
    await h.service.tick()
    assert count() == 2


async def test_health_reports_anchor_state(h):
    h.service.audit.append(None, "t", "x")
    h.service.audit.checkpoint()
    assert (await h.api.get("/api/health")).json()["audit_anchor_ok"] is True
    assert (await h.api.get("/api/audit/head")).json()["anchors_ok"] is True
```

- [ ] **Step 2:** FAIL. **Step 3:** implement points 3 to 5 of the architecture. Checkpoints are deliberately not audited (an audit row per checkpoint would move the head and cause an endless checkpoint loop). The tick test assumes `tick()` on an empty database appends no audit rows: verify with a one-line check first, otherwise assert on the delta. `verify_anchors` problem texts are fixed: `"tail truncated: checkpoint <seq> has no matching entry"`, `"history rewritten: hash differs at <seq>"`, `"bad signature on checkpoint <seq>: <reason>"`, and the tests match on the lowercase words `truncated`, `rewritten`, `signature`.
- [ ] **Step 4:** PASS; full `uv run pytest -q`, `uv run ruff check .`. **Step 5:** commit `AI-48: head in the evidence bundle, scheduled checkpoints, /api/audit/head`.

### Task 3: README note and demo line

- [ ] **Step 1:** Add to `README.md` AI or security section: what the checkpoint proves, that its key is local, and the manual anchoring step (copy `GET /api/audit/head` output into the demo video description or a git commit). Extend `ap2-conformance.md` is not needed (not an AP2 element). Commit `AI-48: README note on audit anchoring`.

## Acceptance criteria

- [ ] AUD-01: deleting the newest audit rows is detected by `verify_anchors` although `verify_chain(full=True)` passes; a forged checkpoint (wrong key) is rejected.
- [ ] Head hash is in the evidence bundle; clean bundles verify exactly as before.
- [ ] Checkpoints are append-only and RLS-locked; `supabase db reset` applies the step.

## Risks

- Truncation between the last checkpoint and now is invisible by design; the shorter the interval the smaller the window (60 s default; set `AUDIT_CHECKPOINT_EVERY_S=5` for the demo).
- Demo reset creates a new schema each time: anchors and chains are per schema; the old schema's tail is anchored by the checkpoint taken just before the switch, and the new chain records `previous_last_hash` already.
- Same-host key: see the honest limit above. Do not oversell it in the pitch; say "tamper-evident", not "tamper-proof".
- Migration step numbers can collide with parallel branches; take the next free multiple of 10 at merge time.
- Owner: Lazare implements; `audit/`, `orchestrator/`, `ap2/` and `supabase/` are Nika's area: review needed. No `contracts.py` change.
