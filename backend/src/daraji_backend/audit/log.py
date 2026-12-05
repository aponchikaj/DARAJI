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
    def __init__(self, conn: psycopg.Connection, lock: threading.RLock):
        self.conn = conn
        self.lock = lock
        self._verified: dict[str, tuple[int, str]] = {}  # schema -> (last good seq, its hash)
        self.schema = ""  # set by ensure_schema(); DB.switch_schema() calls it again
        self.ensure_schema()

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

        The database builds the same text _entry_hash() hashes; verify_chain() re-checks every row in Python,
        so any difference between the two would show up as a broken chain (tests/test_audit_encoding.py).
        """
        detail_json = json.dumps(detail or {}, ensure_ascii=False, sort_keys=True, default=str)
        with self.lock:
            seq, ts, prev, h = self.conn.execute(
                "SELECT seq, ts, prev_hash, hash FROM audit_append(%s, %s, %s, %s)",
                (order_id, actor, action, detail_json),
            ).fetchone()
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
        schema = self.schema
        with self.lock:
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
