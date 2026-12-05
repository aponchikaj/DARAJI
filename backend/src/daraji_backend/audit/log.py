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

from daraji_backend.orchestrator.pg import install_schema

GENESIS = "0" * 64
CHAIN_LOCK_KEY = 0x0DA4A71  # advisory lock key for the audit chain


def _entry_hash(prev_hash: str, ts: str, order_id: str | None, actor: str, action: str, detail: str) -> str:
    body = json.dumps([prev_hash, ts, order_id, actor, action, detail], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(body.encode()).hexdigest()


class AuditLog:
    def __init__(self, conn: psycopg.Connection, lock: threading.RLock):
        self.conn = conn
        self.lock = lock
        self._verified: dict[str, tuple[int, str]] = {}  # schema -> (last good seq, its hash)
        self.ensure_schema()

    def ensure_schema(self) -> None:
        """Tables come from supabase/migrations; install or upgrade them in the current schema."""
        with self.lock:
            schema = self.conn.execute("SELECT current_schema()").fetchone()[0]
            install_schema(self.conn, schema)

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

    def entries(self, order_id: str | None = None, limit: int = 500, after_seq: int = 0) -> list[dict]:
        query = "SELECT seq, ts, order_id, actor, action, detail, prev_hash, hash FROM audit_log WHERE seq > %s"
        args: tuple = (after_seq,)
        if order_id:
            query += " AND order_id = %s"
            args += (order_id,)
        query += " ORDER BY seq LIMIT %s"
        with self.lock:
            rows = self.conn.execute(query, args + (limit,)).fetchall()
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
