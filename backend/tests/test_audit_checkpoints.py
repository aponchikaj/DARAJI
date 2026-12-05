"""AI-48: signed audit head checkpoints detect a truncated tail (AUD-01) that the hash chain alone cannot see."""

from __future__ import annotations

import threading

import psycopg
import pytest

from daraji_backend.ap2 import mandates
from daraji_backend.ap2.bundle import verify_bundle
from daraji_backend.audit import log as audit_mod
from daraji_backend.audit.log import (
    AuditLog,
    audit_head,
    checkpoint_now,
    head_snapshot,
    latest_checkpoint,
    maybe_checkpoint,
    verify_checkpoints,
)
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


def truncate_tail(log, keep: int) -> None:
    """What an attacker with database rights can do: switch the trigger off and cut the newest rows."""
    with log.conn.transaction():
        log.conn.execute("ALTER TABLE audit_log DISABLE TRIGGER audit_no_update")
        log.conn.execute("DELETE FROM audit_log WHERE seq > %s", (keep,))
        log.conn.execute("ALTER TABLE audit_log ENABLE TRIGGER audit_no_update")


def test_empty_log_has_no_checkpoint(log):
    assert checkpoint_now(log) is None and verify_checkpoints(log) == (True, None)


def test_checkpoint_is_signed_with_the_payments_key_and_anchors_the_head(log):
    fill(log, 3)
    cp = checkpoint_now(log)
    assert cp["seq"] == 3 and cp["head_hash"] == log.entries()[-1]["hash"] == audit_head(log)[1]
    claims = mandates.verify(cp["signature"], "payments", verify_exp=False)
    assert claims["type"] == "audit_checkpoint" and claims["seq"] == 3 and claims["schema"] == log.schema
    assert verify_checkpoints(log) == (True, None)


def test_aud01_truncated_tail_passes_the_chain_check_but_not_the_checkpoint(log):
    fill(log, 5)
    checkpoint_now(log)
    truncate_tail(log, keep=3)
    assert log.verify_chain(full=True) == (True, None)  # a shorter chain is still a valid chain
    ok, problem = verify_checkpoints(log)
    assert not ok and problem == "tail truncated: checkpoint 5 has no matching entry"
    assert head_snapshot(log)["anchors_ok"] is False


def test_truncation_then_regrowth_is_seen_as_rewritten_history(log):
    fill(log, 4)
    checkpoint_now(log)
    truncate_tail(log, keep=2)
    log.conn.execute("SELECT setval(pg_get_serial_sequence('audit_log', 'seq'), 3, false)")  # reuse seq 3, 4
    fill(log, 2)
    ok, problem = verify_checkpoints(log)
    assert not ok and "rewritten" in problem


def test_checkpoint_forged_with_another_key_is_rejected(log):
    fill(log, 2)
    seq, head = audit_head(log)
    fake = mandates.sign("agent", {"type": "audit_checkpoint", "schema": log.schema, "seq": seq, "head_hash": head})
    log.conn.execute(
        "INSERT INTO audit_checkpoints (seq, head_hash, signed_at, signature) VALUES (%s, %s, 'now', %s)",
        (seq, head, fake),
    )
    ok, problem = verify_checkpoints(log)
    assert not ok and problem.startswith(f"bad signature on checkpoint {seq}")


def test_checkpoint_row_moved_to_another_seq_is_rejected(log):
    fill(log, 3)
    cp = checkpoint_now(log)
    log.conn.execute(  # valid token, copied to a row that claims a different seq
        "INSERT INTO audit_checkpoints (seq, head_hash, signed_at, signature) VALUES (2, %s, %s, %s)",
        (log.entries()[1]["hash"], cp["signed_at"], cp["signature"]),
    )
    assert verify_checkpoints(log, limit=1) == (True, None)  # only the newest (seq 3): genuine
    ok, problem = verify_checkpoints(log)
    assert not ok and problem == "bad signature on checkpoint 2: claims differ from the row: head_hash, seq"


@pytest.mark.parametrize(
    "sql",
    ["UPDATE audit_checkpoints SET signed_at = 'x'", "DELETE FROM audit_checkpoints", "TRUNCATE audit_checkpoints"],
)
def test_checkpoints_are_append_only(log, sql):
    fill(log, 1)
    checkpoint_now(log)
    with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
        log.conn.execute(sql)


def test_checkpoint_is_idempotent_per_seq_and_writes_no_audit_row(log):
    fill(log, 2)
    a, b = checkpoint_now(log), checkpoint_now(log)
    assert a == b and audit_head(log)[0] == 2
    assert log.conn.execute("SELECT count(*) FROM audit_checkpoints").fetchone()[0] == 1


def test_maybe_checkpoint_respects_interval_and_head_movement(log):
    audit_mod._last_checkpoint_at.pop(log.schema, None)
    fill(log, 1)
    assert maybe_checkpoint(log, 0, now=0.0) is None  # 0 = off
    assert maybe_checkpoint(log, 60, now=100.0)["seq"] == 1
    fill(log, 1)
    assert maybe_checkpoint(log, 60, now=130.0) is None  # too soon
    assert maybe_checkpoint(log, 60, now=161.0)["seq"] == 2
    assert maybe_checkpoint(log, 60, now=300.0) is None  # head did not move
    assert latest_checkpoint(log)["seq"] == 2


def test_bundle_head_is_optional_and_checked_when_present(log):
    fill(log, 3)
    checkpoint_now(log)
    entries = log.entries()
    head = head_snapshot(log)
    assert head["anchors_ok"] is True and head["seq"] == 3

    def bundle(h):
        return {"audit": entries, "audit_head": {k: h.get(k) for k in ("seq", "hash", "checkpoint")}}

    def problems(b):
        return [p for p in verify_bundle(b)["problems"] if p.startswith("audit_head")]

    assert problems(bundle(head)) == []
    assert problems({"audit": entries}) == []  # no key, no check (bundles built before AI-48)
    assert "newer than the recorded head" in problems(bundle(head | {"seq": 2}))[0]
    forged = head | {"checkpoint": head["checkpoint"] | {"head_hash": "f" * 64}}
    assert "signature" in problems(bundle(forged))[0]


async def test_service_bundle_shape_unchanged_and_accepts_the_head(h):
    """Service bundles carry the audit head (AI-48 wired); build_bundle without it keeps the old keys."""
    from daraji_backend.ap2.bundle import build_bundle

    order = await h.held()
    b = h.service.evidence_bundle(order.order_id)
    assert "audit_head" in b and verify_bundle(b)["ok"]
    audit = h.service.audit
    checkpoint_now(audit)
    o = h.service._order(order.order_id)
    b2 = build_bundle(
        o, h.service.db.get_mandate(o.mandate_id), h.service.db.photos(o.order_id), audit.entries(o.order_id),
        audit_head=head_snapshot(audit),
    )  # fmt: skip
    assert b2["audit_head"]["checkpoint"]["seq"] >= 1
    assert verify_bundle(b2) == verify_bundle(b)
