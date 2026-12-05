"""Postgres (ლოკალური ან Supabase): mandates, orders, photos (+ audit_log, audit/log.py-ში).

მოდელი JSONB-ში ინახება; ძიების ველები (state, pay_id, mandate_id) ცალკე სვეტებია.
"""
from __future__ import annotations

import threading
from typing import Optional

from psycopg.types.json import Jsonb

from daraji_backend.audit.log import DDL_LOCK_KEY, AuditLog
from daraji_backend.contracts import OpenMandate, Order, OrderState
from daraji_backend.orchestrator.pg import connect, use_schema

_STATES = ", ".join(f"'{s.value}'" for s in OrderState)

SCHEMA = f"""
CREATE SEQUENCE IF NOT EXISTS mandate_seq START 1001;
CREATE SEQUENCE IF NOT EXISTS order_seq START 1001;
CREATE TABLE IF NOT EXISTS mandates (
    mandate_id TEXT PRIMARY KEY,
    status TEXT NOT NULL CHECK (status IN ('draft', 'active', 'closed')),
    data JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    mandate_id TEXT NOT NULL REFERENCES mandates(mandate_id),
    state TEXT NOT NULL CHECK (state IN ({_STATES})),
    pay_id TEXT UNIQUE,
    data JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS orders_mandate ON orders(mandate_id);
CREATE INDEX IF NOT EXISTS orders_state ON orders(state);
CREATE TABLE IF NOT EXISTS photos (
    photo_id BIGSERIAL PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES orders(order_id),
    sha256 TEXT NOT NULL,
    path TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS photos_sha ON photos(sha256);
"""

_SEQUENCES = {"mandate": "mandate_seq", "order": "order_seq"}


class DB:
    def __init__(self, url: str, schema: str = "public"):
        self.lock = threading.RLock()
        self.schema = schema
        self.conn = connect(url, schema)
        self.audit = AuditLog(self.conn, self.lock)
        self._ensure_tables()

    def _ensure_tables(self) -> None:
        with self.lock, self.conn.transaction():
            self.conn.execute("SELECT pg_advisory_xact_lock(%s)", (DDL_LOCK_KEY,))
            self.conn.execute(SCHEMA)

    def switch_schema(self, schema: str) -> None:
        """დემოს reset: ახალი schema, ცარიელი ცხრილებით. ძველი მონაცემები და audit ადგილზე რჩება.

        self.audit იგივე ობიექტია, ამიტომ მასზე მიბმული ყველა მოდული ავტომატურად ახალ schema-ში წერს.
        """
        with self.lock:
            use_schema(self.conn, schema)
            self.schema = schema
            self.audit.ensure_schema()
            self._ensure_tables()

    def close(self) -> None:
        self.conn.close()

    def next_id(self, name: str) -> int:
        with self.lock:
            return self.conn.execute(f"SELECT nextval('{_SEQUENCES[name]}')").fetchone()[0]

    # --- mandates
    def save_mandate(self, m: OpenMandate) -> None:
        with self.lock:
            self.conn.execute(
                "INSERT INTO mandates (mandate_id, status, data) VALUES (%s,%s,%s) "
                "ON CONFLICT (mandate_id) DO UPDATE SET status=EXCLUDED.status, data=EXCLUDED.data, updated_at=now()",
                (m.mandate_id, m.status, Jsonb(m.model_dump(mode="json"))))

    def get_mandate(self, mandate_id: str) -> Optional[OpenMandate]:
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
                (o.order_id, o.mandate_id, o.state.value, o.pay_id, Jsonb(o.model_dump(mode="json"))))

    def get_order(self, order_id: str) -> Optional[Order]:
        with self.lock:
            row = self.conn.execute("SELECT data FROM orders WHERE order_id=%s", (order_id,)).fetchone()
        return Order.model_validate(row[0]) if row else None

    def get_order_by_pay_id(self, pay_id: str) -> Optional[Order]:
        with self.lock:
            row = self.conn.execute("SELECT data FROM orders WHERE pay_id=%s", (pay_id,)).fetchone()
        return Order.model_validate(row[0]) if row else None

    def list_orders(self, states: Optional[set[OrderState]] = None,
                    mandate_id: Optional[str] = None) -> list[Order]:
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
            self.conn.execute("INSERT INTO photos (order_id, sha256, path, created_at) VALUES (%s,%s,%s,%s)",
                              (order_id, sha256, path, created_at))

    def photo_orders(self, sha256: str) -> list[str]:
        with self.lock:
            rows = self.conn.execute("SELECT DISTINCT order_id FROM photos WHERE sha256=%s", (sha256,)).fetchall()
        return [r[0] for r in rows]

    def photos(self, order_id: str) -> list[dict]:
        with self.lock:
            rows = self.conn.execute(
                "SELECT sha256, path, created_at FROM photos WHERE order_id=%s ORDER BY photo_id",
                (order_id,)).fetchall()
        return [{"sha256": r[0], "path": r[1], "created_at": r[2]} for r in rows]
