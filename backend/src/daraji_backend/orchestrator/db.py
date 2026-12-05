"""Postgres (local or Supabase): mandates, orders, photos (+ audit_log in audit/log.py).

Models are stored as JSONB; lookup fields (state, pay_id, mandate_id) are separate columns.
Tables come from supabase/migrations (daraji_admin.install_schema); this module never runs DDL.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from daraji_backend.audit.log import AuditLog
from daraji_backend.contracts import OpenMandate, Order, OrderState
from daraji_backend.orchestrator.pg import connect, install_schema, use_schema

_SEQUENCES = {"mandate": "mandate_seq", "order": "order_seq"}


class DB:
    def __init__(self, url: str, schema: str = "public"):
        self.url = url
        self._tx_depth = 0  # >0 while DB.transaction() is open; nested blocks become savepoints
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

    def _ensure_tables(self) -> None:
        with self.lock:
            install_schema(self.conn, self.schema)

    def switch_schema(self, schema: str) -> None:
        """Demo reset: a new schema with empty tables. Old data and audit stay where they are.

        self.audit is the same object, so every module holding it writes to the new schema.
        """
        with self.lock:
            use_schema(self.conn, schema)
            self.schema = schema
            self.audit.ensure_schema()
            self._ensure_tables()

    def close(self) -> None:
        self._conn.close()

    @contextmanager
    def transaction(self):
        """One commit for several writes, e.g. a state change and its audit entry.

        Pipeline mode with plain BEGIN/COMMIT: statements go out without waiting for each reply, so a state
        change plus its audit entry costs two network round trips instead of ~9 (each 30-80 ms on hosted
        Supabase). A nested block is a SAVEPOINT: if it fails, only its own writes are undone.
        """
        with self.lock:
            if self._tx_depth:
                yield from self._savepoint()
                return
            self._tx_depth = 1
            try:
                with self.conn.pipeline():  # leaving the block sends COMMIT and waits once
                    self.conn.execute("BEGIN")
                    yield
                    self.conn.execute("COMMIT")
            except BaseException:
                _rollback(self.conn)
                raise
            finally:
                self._tx_depth = 0

    def _savepoint(self):
        name = sql.Identifier(f"daraji_sp{self._tx_depth}")
        self.conn.execute(sql.SQL("SAVEPOINT {}").format(name))
        self._tx_depth += 1
        try:
            yield
        except BaseException:
            self.conn.execute(sql.SQL("ROLLBACK TO SAVEPOINT {}").format(name))
            raise
        else:
            self.conn.execute(sql.SQL("RELEASE SAVEPOINT {}").format(name))
        finally:
            self._tx_depth -= 1

    def next_id(self, name: str) -> int:
        with self.lock:
            return self.conn.execute("SELECT nextval(%s::regclass)", (_SEQUENCES[name],)).fetchone()[0]

    # --- mandates
    def save_mandate(self, m: OpenMandate) -> None:
        with self.lock:
            self.conn.execute(
                "INSERT INTO mandates (mandate_id, status, data) VALUES (%s,%s,%s) "
                "ON CONFLICT (mandate_id) DO UPDATE SET status=EXCLUDED.status, data=EXCLUDED.data, updated_at=now()",
                (m.mandate_id, m.status, Jsonb(m.model_dump(mode="json"))),
            )

    def get_mandate(self, mandate_id: str) -> OpenMandate | None:
        with self.lock:
            row = self.conn.execute("SELECT data FROM mandates WHERE mandate_id=%s", (mandate_id,)).fetchone()
        return OpenMandate.model_validate(row[0]) if row else None

    # --- orders
    def save_order(self, o: Order) -> None:
        with self.lock:
            self.conn.execute(
                "INSERT INTO orders (order_id, mandate_id, state, pay_id, data) VALUES (%s,%s,%s,%s,%s) "
                "ON CONFLICT (order_id) DO UPDATE SET state=EXCLUDED.state, pay_id=EXCLUDED.pay_id, "
                "data=EXCLUDED.data, updated_at=now()",
                (o.order_id, o.mandate_id, o.state.value, o.pay_id, Jsonb(o.model_dump(mode="json"))),
            )

    def get_order(self, order_id: str) -> Order | None:
        with self.lock:
            row = self.conn.execute("SELECT data FROM orders WHERE order_id=%s", (order_id,)).fetchone()
        return Order.model_validate(row[0]) if row else None

    def get_order_by_pay_id(self, pay_id: str) -> Order | None:
        with self.lock:
            row = self.conn.execute("SELECT data FROM orders WHERE pay_id=%s", (pay_id,)).fetchone()
        return Order.model_validate(row[0]) if row else None

    def list_orders(self, states: set[OrderState] | None = None, mandate_id: str | None = None) -> list[Order]:
        sql, where, args = "SELECT data FROM orders", [], []
        if states:
            where.append("state = ANY(%s)")
            args.append([s.value for s in states])
        if mandate_id:
            where.append("mandate_id = %s")
            args.append(mandate_id)
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY order_id"
        with self.lock:
            rows = self.conn.execute(sql, args).fetchall()
        return [Order.model_validate(r[0]) for r in rows]

    # --- photos
    def add_photo(self, order_id: str, sha256: str, path: str, created_at: str) -> None:
        with self.lock:
            self.conn.execute(
                "INSERT INTO photos (order_id, sha256, path, created_at) VALUES (%s,%s,%s,%s)",
                (order_id, sha256, path, created_at),
            )

    def photo_orders(self, sha256: str) -> list[str]:
        with self.lock:
            rows = self.conn.execute("SELECT DISTINCT order_id FROM photos WHERE sha256=%s", (sha256,)).fetchall()
        return [r[0] for r in rows]

    def photos(self, order_id: str) -> list[dict]:
        with self.lock:
            rows = self.conn.execute(
                "SELECT sha256, path, created_at FROM photos WHERE order_id=%s ORDER BY photo_id", (order_id,)
            ).fetchall()
        return [{"sha256": r[0], "path": r[1], "created_at": r[2].isoformat()} for r in rows]


def _rollback(conn: psycopg.Connection) -> None:
    """Undo an open transaction after an error (a DB error or one raised by the caller's code)."""
    if conn.closed or conn.broken:
        return  # nothing to undo; DB.conn reconnects on next use
    try:
        conn.execute("ROLLBACK")
    except psycopg.Error:
        pass
