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
