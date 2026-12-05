"""Audit log: one Postgres table, append-only, SHA-256 hash chain.

ts and detail are stored as text so the hash is re-checked from exactly the same bytes.
Appends are serialized with pg_advisory_xact_lock, however many processes write.
"""

from __future__ import annotations

import hashlib
import json
import threading
from typing import Any

import psycopg

from daraji_backend.orchestrator.pg import install_schema

GENESIS = "0" * 64
CHAIN_LOCK_KEY = 0x0DA4A71  # advisory lock key for the audit chain (= 14305905 in SQL audit_append)


def _entry_hash(prev_hash: str, ts: str, order_id: str | None, actor: str, action: str, detail: str) -> str:
    body = json.dumps([prev_hash, ts, order_id, actor, action, detail], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(body.encode()).hexdigest()


class AuditLog:
    def __init__(self, conn: psycopg.Connection, lock: threading.RLock, reconnect=None):
        self._conn = conn
        self._reconnect = reconnect  # DB passes its conn getter: a dropped connection is reopened here too
        self.lock = lock
        self._verified: dict[str, tuple[int, str]] = {}  # schema -> (last good seq, its hash)
        self.schema = ""  # set by ensure_schema(); DB.switch_schema() calls it again
        self.ensure_schema()

    @property
    def conn(self) -> psycopg.Connection:
        """The DB's live connection. Without this an audit-only caller (GET /api/health, /api/audit) kept a dead
        connection after a Postgres restart until some other DB call happened to reconnect."""
        return self._reconnect() if self._reconnect else self._conn

    @conn.setter
    def conn(self, value: psycopg.Connection) -> None:
        self._conn = value

    def ensure_schema(self) -> None:
        """Tables come from supabase/migrations; install or upgrade them in the current schema."""
        with self.lock:
            self.schema = self.conn.execute("SELECT current_schema()").fetchone()[0]
            install_schema(self.conn, self.schema)

    def last_hash(self) -> tuple[int, str]:
        """(entry count, last hash): used to anchor a new chain to the old one on demo reset."""
        with self.lock:
            row = self.conn.execute(
                "SELECT count(*), (SELECT hash FROM audit_log ORDER BY seq DESC LIMIT 1) FROM audit_log"
            ).fetchone()
        return row[0], row[1] or GENESIS

    def append(self, order_id: str | None, actor: str, action: str, detail: dict[str, Any] | None = None) -> dict:
        """One network round trip: SQL audit_append() takes the chain lock, links to the newest hash, inserts.

        Inside DB.transaction() (pipeline mode) the call is queued without waiting for its reply, so a state
        change plus its audit entry costs one round trip; any error still surfaces at commit and rolls the
        whole block back. Then seq/ts/prev_hash/hash in the returned dict are None (nothing reads them).

        The database builds the same text _entry_hash() hashes; verify_chain() re-checks every row in Python,
        so any difference between the two would show up as a broken chain (tests/test_audit_encoding.py).
        """
        detail_json = json.dumps(detail or {}, ensure_ascii=False, sort_keys=True, default=str)
        entry = {"order_id": order_id, "actor": actor, "action": action, "detail": detail or {}}
        query = "SELECT seq, ts, prev_hash, hash FROM audit_append(%s, %s, %s, %s)"
        args = (order_id, actor, action, detail_json)
        with self.lock:
            if self.conn.pgconn.pipeline_status != psycopg.pq.PipelineStatus.OFF:
                self.conn.execute(query, args)
                return {"seq": None, "ts": None, "prev_hash": None, "hash": None, **entry}
            seq, ts, prev, h = self.conn.execute(query, args).fetchone()
        return {"seq": seq, "ts": ts, "prev_hash": prev, "hash": h, **entry}

    _COLS = "seq, ts, order_id, actor, action, detail, prev_hash, hash"

    def entries(self, order_id: str | None = None, limit: int = 500, after_seq: int = 0) -> list[dict]:
        query, args = self._entries_query(order_id, limit, after_seq)
        with self.lock:
            rows = self.conn.execute(query, args).fetchall()
        return self._to_entries(rows)

    def order_entries(self, order_id: str, page: int = 500) -> list[dict]:
        """Every entry of one order, oldest first (paged by seq; entries() stops at one page)."""
        out: list[dict] = []
        while True:
            rows = self.entries(order_id, limit=page, after_seq=out[-1]["seq"] if out else 0)
            out += rows
            if len(rows) < page:
                return out

    def verify_chain(self, full: bool = False) -> tuple[bool, int | None]:
        """(True, None) if the chain is intact, else (False, first broken seq).

        Default: checks only rows added since the last good check in this schema (cheap for 2 s polling;
        rows cannot change afterwards because of the append-only triggers). full=True re-hashes everything.
        """
        start_seq, prev, query, args = self._verify_query(full)
        with self.lock:
            rows = self.conn.execute(query, args).fetchall()
        return self._check(start_seq, prev, rows)

    def poll(
        self, order_id: str | None = None, after_seq: int = 0, full: bool = False, limit: int = 500
    ) -> tuple[bool, int | None, list[dict]]:
        """verify_chain() + entries() in one network round trip (both queries go out in one pipeline)."""
        start_seq, prev, vq, va = self._verify_query(full)
        eq, ea = self._entries_query(order_id, limit, after_seq)
        with self.lock:
            with self.conn.pipeline():
                vcur = self.conn.execute(vq, va)
                ecur = self.conn.execute(eq, ea)
            vrows, erows = vcur.fetchall(), ecur.fetchall()  # results arrived with the pipeline's single sync
        ok, broken = self._check(start_seq, prev, vrows)
        return ok, broken, self._to_entries(erows)

    def _entries_query(self, order_id: str | None, limit: int, after_seq: int) -> tuple[str, tuple]:
        query = f"SELECT {self._COLS} FROM audit_log WHERE seq > %s"
        args: tuple = (after_seq,)
        if order_id:
            query += " AND order_id = %s"
            args += (order_id,)
        return query + " ORDER BY seq LIMIT %s", args + (limit,)

    def _verify_query(self, full: bool) -> tuple[int, str, str, tuple]:
        start_seq, prev = (0, GENESIS) if full else self._verified.get(self.schema, (0, GENESIS))
        return start_seq, prev, f"SELECT {self._COLS} FROM audit_log WHERE seq > %s ORDER BY seq", (start_seq,)

    def _check(self, start_seq: int, prev: str, rows: list) -> tuple[bool, int | None]:
        last_seq = start_seq
        for seq, ts, order_id, actor, action, detail, prev_hash, h in rows:
            if prev_hash != prev or _entry_hash(prev, ts, order_id, actor, action, detail) != h:
                self._verified.pop(self.schema, None)
                return False, seq
            prev, last_seq = h, seq
        self._verified[self.schema] = (last_seq, prev)
        return True, None

    @staticmethod
    def _to_entries(rows: list) -> list[dict]:
        return [
            {
                "seq": r[0],
                "ts": r[1],
                "order_id": r[2],
                "actor": r[3],
                "action": r[4],
                "detail": json.loads(r[5]),
                "prev_hash": r[6],
                "hash": r[7],
            }
            for r in rows
        ]


# --- AI-48: signed checkpoints of the chain head (AUD-01) ---------------------------------------------------------
#
# A hash chain proves order, not completeness: delete the newest rows and the rest still verifies. A checkpoint
# row in audit_checkpoints (schema step 120, append-only) says "entry <seq> with hash <head_hash> existed",
# signed with the payments key (ES256 JWT). verify_checkpoints() then detects a cut tail or a rewritten history.
# Checkpoints are deliberately not audited themselves: an audit row would move the head and loop forever.
# Honest limit: the key lives in KEY_DIR on the same host; someone with the database AND the key can forge.
# Publishing the head hash outside the system (README, commit, video) is the real anchor.

CHECKPOINT_TYPE = "audit_checkpoint"
CHECKPOINT_SIGNER = "payments"
_last_checkpoint_at: dict[str, float] = {}  # schema -> monotonic time of the last maybe_checkpoint() write


def audit_head(audit: AuditLog) -> tuple[int, str]:
    """(seq, hash) of the newest audit entry; (0, GENESIS) for an empty log."""
    with audit.lock:
        row = audit.conn.execute("SELECT seq, hash FROM audit_log ORDER BY seq DESC LIMIT 1").fetchone()
    return (row[0], row[1]) if row else (0, GENESIS)


def _checkpoint_row(row: tuple) -> dict:
    return {"seq": row[0], "head_hash": row[1], "signed_at": row[2], "signature": row[3]}


def latest_checkpoint(audit: AuditLog) -> dict | None:
    with audit.lock:
        row = audit.conn.execute(
            "SELECT seq, head_hash, signed_at, signature FROM audit_checkpoints ORDER BY seq DESC LIMIT 1"
        ).fetchone()
    return _checkpoint_row(row) if row else None


def checkpoint_now(audit: AuditLog) -> dict | None:
    """Sign and store the current head. Idempotent per seq (returns the stored row). None for an empty log."""
    from datetime import UTC, datetime

    from daraji_backend.ap2 import mandates

    seq, head_hash = audit_head(audit)
    if seq == 0:
        return None
    signed_at = datetime.now(UTC).isoformat(timespec="seconds")
    claims = {"type": CHECKPOINT_TYPE, "schema": audit.schema, "seq": seq, "head_hash": head_hash}
    signature = mandates.sign(CHECKPOINT_SIGNER, {**claims, "signed_at": signed_at})
    with audit.lock:
        audit.conn.execute(
            "INSERT INTO audit_checkpoints (seq, head_hash, signed_at, signature) VALUES (%s, %s, %s, %s) "
            "ON CONFLICT (seq) DO NOTHING",
            (seq, head_hash, signed_at, signature),
        )
        row = audit.conn.execute(
            "SELECT seq, head_hash, signed_at, signature FROM audit_checkpoints WHERE seq = %s", (seq,)
        ).fetchone()
    return _checkpoint_row(row)


def maybe_checkpoint(audit: AuditLog, every_s: float, now: float | None = None) -> dict | None:
    """For a periodic worker: checkpoint when `every_s` passed since the last one and the head moved. 0 = off."""
    import time

    if every_s <= 0:
        return None
    now = time.monotonic() if now is None else now
    if now - _last_checkpoint_at.get(audit.schema, float("-inf")) < every_s:
        return None
    _last_checkpoint_at[audit.schema] = now
    last = latest_checkpoint(audit)
    seq, _ = audit_head(audit)
    if seq == 0 or (last and last["seq"] >= seq):
        return None
    return checkpoint_now(audit)


_good_signatures: dict[tuple, object] = {}  # checkpoint fields -> payments public key that verified them
_MAX_GOOD_SIGNATURES = 4096


def check_checkpoint_signature(cp: dict, schema: str | None = None) -> str | None:
    """None when the checkpoint's JWT is signed by the payments key and its claims match its fields.

    A good result is remembered per (fields, public key): checkpoint rows are append-only, so GET /api/audit/head
    (polled, verifies the newest 50) does not re-run 50 ES256 verifications every time. A different key object
    (rotation, test key reset) misses the cache; failures are never cached.
    """
    from daraji_backend.ap2 import keys, mandates

    cache_key = (schema, cp.get("seq"), cp.get("head_hash"), cp.get("signed_at", _NO_FIELD), cp.get("signature"))
    try:
        public = keys.public_key(CHECKPOINT_SIGNER)
    except Exception:  # noqa: BLE001 - no key: let mandates.verify report it
        public = None
    if public is not None and _good_signatures.get(cache_key) is public:
        return None
    reason = _check_checkpoint_signature(cp, schema, mandates)
    if reason is None and public is not None:
        if len(_good_signatures) >= _MAX_GOOD_SIGNATURES:
            _good_signatures.clear()
        _good_signatures[cache_key] = public
    return reason


_NO_FIELD = object()


def _check_checkpoint_signature(cp: dict, schema: str | None, mandates) -> str | None:

    try:
        claims = mandates.verify(cp.get("signature") or "", CHECKPOINT_SIGNER, verify_exp=False)
    except mandates.SignatureError as exc:
        return str(exc)
    expected = {"type": CHECKPOINT_TYPE, "seq": cp.get("seq"), "head_hash": cp.get("head_hash")}
    if "signed_at" in cp:
        expected["signed_at"] = cp["signed_at"]
    if schema is not None:
        expected["schema"] = schema
    wrong = sorted(k for k, v in expected.items() if claims.get(k) != v)
    return f"claims differ from the row: {', '.join(wrong)}" if wrong else None


def verify_checkpoints(audit: AuditLog, limit: int = 50) -> tuple[bool, str | None]:
    """(True, None) when the latest `limit` checkpoints are validly signed and audit_log still matches them.

    Problems (first one found, newest checkpoint first):
      "bad signature on checkpoint <seq>: <reason>"
      "tail truncated: checkpoint <seq> has no matching entry"
      "history rewritten: hash differs at <seq>"
    """
    with audit.lock:
        rows = audit.conn.execute(
            "SELECT c.seq, c.head_hash, c.signed_at, c.signature, a.hash FROM audit_checkpoints c "
            "LEFT JOIN audit_log a ON a.seq = c.seq ORDER BY c.seq DESC LIMIT %s",
            (limit,),
        ).fetchall()
    for row in rows:
        cp, entry_hash = _checkpoint_row(row[:4]), row[4]
        if reason := check_checkpoint_signature(cp, audit.schema):
            return False, f"bad signature on checkpoint {cp['seq']}: {reason}"
        if entry_hash is None:
            return False, f"tail truncated: checkpoint {cp['seq']} has no matching entry"
        if entry_hash != cp["head_hash"]:
            return False, f"history rewritten: hash differs at {cp['seq']}"
    return True, None


def head_snapshot(audit: AuditLog, verify_limit: int = 1) -> dict:
    """For GET /api/audit/head and the evidence bundle: head now, newest checkpoint, anchor check."""
    seq, head_hash = audit_head(audit)
    ok, problem = verify_checkpoints(audit, limit=verify_limit)
    return {"seq": seq, "hash": head_hash, "checkpoint": latest_checkpoint(audit), "anchors_ok": ok, "problem": problem}
