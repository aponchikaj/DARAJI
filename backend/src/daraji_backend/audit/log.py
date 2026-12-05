"""Audit log: one Postgres table, append-only, SHA-256 hash chain.

ts and detail are stored as text so the hash is re-checked from exactly the same bytes.
Appends are serialized with pg_advisory_xact_lock, however many processes write.
"""

from __future__ import annotations

import hashlib
import json
import threading
from datetime import UTC, datetime
from typing import Any

import psycopg

GENESIS = "0" * 64
CHAIN_LOCK_KEY = 0x0DA4A71  # advisory lock key for the audit chain
DDL_LOCK_KEY = 0x0DA4A70  # schema creation: processes starting at once do not deadlock

SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_log (
    seq BIGSERIAL PRIMARY KEY,
    ts TEXT NOT NULL,
    order_id TEXT,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    hash TEXT NOT NULL UNIQUE
);
CREATE INDEX IF NOT EXISTS audit_log_order ON audit_log(order_id);
CREATE OR REPLACE FUNCTION audit_log_append_only() RETURNS trigger AS $$
BEGIN RAISE EXCEPTION 'audit_log is append-only'; END;
$$ LANGUAGE plpgsql;
CREATE OR REPLACE TRIGGER audit_no_update BEFORE UPDATE OR DELETE ON audit_log
FOR EACH ROW EXECUTE FUNCTION audit_log_append_only();
CREATE OR REPLACE TRIGGER audit_no_truncate BEFORE TRUNCATE ON audit_log
FOR EACH STATEMENT EXECUTE FUNCTION audit_log_append_only();
"""


def _entry_hash(prev_hash: str, ts: str, order_id: str | None, actor: str, action: str, detail: str) -> str:
    body = json.dumps([prev_hash, ts, order_id, actor, action, detail], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(body.encode()).hexdigest()


class AuditLog:
    def __init__(self, conn: psycopg.Connection, lock: threading.RLock):
        self.conn = conn
        self.lock = lock
        self.ensure_schema()

    def ensure_schema(self) -> None:
        with self.lock, self.conn.transaction():
            self.conn.execute("SELECT pg_advisory_xact_lock(%s)", (DDL_LOCK_KEY,))
            self.conn.execute(SCHEMA)

    def last_hash(self) -> tuple[int, str]:
        """(entry count, last hash): used to anchor a new chain to the old one on demo reset."""
        with self.lock:
            row = self.conn.execute(
                "SELECT count(*), (SELECT hash FROM audit_log ORDER BY seq DESC LIMIT 1) FROM audit_log"
            ).fetchone()
        return row[0], row[1] or GENESIS

    def append(self, order_id: str | None, actor: str, action: str, detail: dict[str, Any] | None = None) -> dict:
        detail_json = json.dumps(detail or {}, ensure_ascii=False, sort_keys=True, default=str)
        with self.lock, self.conn.transaction():
            self.conn.execute("SELECT pg_advisory_xact_lock(%s)", (CHAIN_LOCK_KEY,))
            ts = datetime.now(UTC).astimezone().isoformat(timespec="microseconds")
            row = self.conn.execute("SELECT hash FROM audit_log ORDER BY seq DESC LIMIT 1").fetchone()
            prev = row[0] if row else GENESIS
            h = _entry_hash(prev, ts, order_id, actor, action, detail_json)
            seq = self.conn.execute(
                "INSERT INTO audit_log (ts, order_id, actor, action, detail, prev_hash, hash) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING seq",
                (ts, order_id, actor, action, detail_json, prev, h),
            ).fetchone()[0]
        return {
            "seq": seq,
            "ts": ts,
            "order_id": order_id,
            "actor": actor,
            "action": action,
            "detail": detail or {},
            "prev_hash": prev,
            "hash": h,
        }

    def entries(self, order_id: str | None = None, limit: int = 500) -> list[dict]:
        sql = "SELECT seq, ts, order_id, actor, action, detail, prev_hash, hash FROM audit_log"
        args: tuple = ()
        if order_id:
            sql += " WHERE order_id = %s"
            args = (order_id,)
        sql += " ORDER BY seq LIMIT %s"
        with self.lock:
            rows = self.conn.execute(sql, args + (limit,)).fetchall()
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

    def verify_chain(self) -> tuple[bool, int | None]:
        """(True, None) if the chain is intact, else (False, first broken seq)."""
        prev = GENESIS
        with self.lock:
            rows = self.conn.execute(
                "SELECT seq, ts, order_id, actor, action, detail, prev_hash, hash FROM audit_log ORDER BY seq"
            ).fetchall()
        for seq, ts, order_id, actor, action, detail, prev_hash, h in rows:
            if prev_hash != prev or _entry_hash(prev, ts, order_id, actor, action, detail) != h:
                return False, seq
            prev = h
        return True, None
