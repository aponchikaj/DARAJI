"""Postgres (local or Supabase): mandates, orders, photos (+ audit_log in audit/log.py).

Models are stored as JSONB; lookup fields (state, pay_id, mandate_id) are separate columns.
Tables come from supabase/migrations (daraji_admin.install_schema); this module never runs DDL.
"""

from __future__ import annotations

import logging
import threading
import time
from contextlib import contextmanager
from datetime import timedelta

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from daraji_backend.audit.log import AuditLog
from daraji_backend.contracts import OpenMandate, Order, OrderState
from daraji_backend.orchestrator.pg import connect, install_schema, use_schema

_SEQUENCES = {"mandate": "mandate_seq", "order": "order_seq"}
RECONNECT_BACKOFF_S = 2.0
log = logging.getLogger("daraji.db")


class DB:
    def __init__(self, url: str, schema: str = "public"):
        self.url = url
        self._tx_depth = 0  # >0 while DB.transaction() is open; nested blocks become savepoints
        self.lock = threading.RLock()
        self.schema = schema
        self._conn = connect(url, schema)
        self._retry_at = 0.0  # monotonic time before which a failed reconnect is not retried
        self.audit = AuditLog(self._conn, self.lock, reconnect=lambda: self.conn)
        self._ensure_tables()

    @property
    def conn(self) -> psycopg.Connection:
        """The shared connection, reopened on the same schema if the last one died (wifi drop, DB restart).

        Never after close(): a reopen would run CREATE SCHEMA again and could recreate a schema the caller
        dropped (test teardown, a late tick after shutdown) and write rows into it.
        """
        if getattr(self, "_closed", False):
            raise psycopg.OperationalError("DB is closed")
        if self._conn.closed or self._conn.broken:
            with self.lock:
                if self._conn.closed or self._conn.broken:
                    self._reopen()
        return self._conn

    def _reopen(self) -> None:
        """Reconnect after the connection died. While Postgres is down, fail fast for RECONNECT_BACKOFF_S after a
        failed attempt: DB calls run on the event loop, and a 10 s connect timeout per request would freeze it."""
        now = time.monotonic()
        if now < self._retry_at:
            raise psycopg.OperationalError("database unavailable (reconnect backoff)")
        try:
            self._conn = connect(self.url, self.schema)
        except Exception:
            self._retry_at = time.monotonic() + RECONNECT_BACKOFF_S
            raise
        self._retry_at = 0.0
        log.warning("database connection reopened (schema %s)", self.schema)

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
        self._closed = True  # insert_llm_call must not reopen a closed DB (it would recreate a dropped schema)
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

    def list_orders_page(
        self, limit: int, cursor: str | None = None, states: set[OrderState] | None = None
    ) -> tuple[list[Order], str | None]:
        """One page of orders, newest first (created_at DESC, order_id DESC), plus the next page's cursor.

        Keyset paging through orders_created (schema step 210); the cursor is the same opaque format as /api/me/*.
        Raises users.repo.BadCursor for a cursor that does not decode.
        """
        from daraji_backend.users.repo import decode_cursor, encode_cursor

        where, args = [], []
        if states:
            where.append("state = ANY(%s)")
            args.append([s.value for s in states])
        c = decode_cursor(cursor)
        if c:
            where.append("(created_at, order_id) < (%s::timestamptz, %s)")
            args.extend(c)
        query = "SELECT created_at, order_id, data FROM orders"
        if where:
            query += " WHERE " + " AND ".join(where)
        query += " ORDER BY created_at DESC, order_id DESC LIMIT %s"
        args.append(limit + 1)
        with self.lock:
            rows = self.conn.execute(query, args).fetchall()
        nxt = encode_cursor(rows[limit - 1][0], rows[limit - 1][1]) if len(rows) > limit else None
        return [Order.model_validate(r[2]) for r in rows[:limit]], nxt

    def checkout_in_use(self, merchant_id: str, checkout_id: str) -> Order | None:
        """The first order (by order_id) that holds this merchant checkout and is not DENIED/PAYMENT_FAILED.

        One index lookup (orders_checkout_key, schema step 130) instead of loading every order.
        """
        with self.lock:
            row = self.conn.execute(CHECKOUT_IN_USE, (merchant_id, checkout_id)).fetchone()
        return Order.model_validate(row[0]) if row else None

    def recent_spend(self, now) -> tuple[float, float]:
        """V1 input: (last hour, last 24 h) sums of order totals in SPEND_STATES by orders.spend_at, rounded to 2.

        spend_at = payment_created_at, else created_at (trigger, schema step 130). Like the age check it replaces,
        a spend_at after `now` counts in both windows.
        """
        with self.lock:
            hour, day = self.conn.execute(RECENT_SPEND, (now - timedelta(hours=1), now - timedelta(days=1))).fetchone()
        return round(float(hour), 2), round(float(day), 2)

    # --- photos
    def add_photo(self, order_id: str, sha256: str, path: str, created_at: str, phash: str | None = None) -> None:
        """One photo row; phash (AI-59) goes into the same INSERT when known."""
        with self.lock:
            self.conn.execute(
                "INSERT INTO photos (order_id, sha256, path, created_at, phash) VALUES (%s,%s,%s,%s,%s)",
                (order_id, sha256, path, created_at, phash),
            )

    def photo_orders(self, sha256: str) -> list[str]:
        return self.photo_orders_many([sha256]).get(sha256, [])

    def photo_orders_many(self, sha256s: list[str]) -> dict[str, list[str]]:
        """sha256 -> order ids holding that photo, for several photos in one query."""
        if not sha256s:
            return {}
        with self.lock:
            rows = self.conn.execute(
                "SELECT DISTINCT sha256, order_id FROM photos WHERE sha256 = ANY(%s) ORDER BY sha256, order_id",
                (list(dict.fromkeys(sha256s)),),
            ).fetchall()
        out: dict[str, list[str]] = {}
        for sha, order_id in rows:
            out.setdefault(sha, []).append(order_id)
        return out

    def set_photo_phash(self, order_id: str, sha256: str, phash: str) -> None:
        """AI-59: perceptual hash of a stored photo (photos.phash, schema step 110)."""
        with self.lock:
            self.conn.execute(
                "UPDATE photos SET phash=%s WHERE order_id=%s AND sha256=%s AND phash IS NULL",
                (phash, order_id, sha256),
            )

    def other_phashes(self, order_id: str) -> list[tuple[str, str]]:
        """(order_id, phash) of every hashed photo that belongs to another order."""
        with self.lock:
            rows = self.conn.execute(
                "SELECT order_id, phash FROM photos WHERE order_id<>%s AND phash IS NOT NULL ORDER BY photo_id",
                (order_id,),
            ).fetchall()
        return [(r[0], r[1]) for r in rows]

    def photos(self, order_id: str) -> list[dict]:
        with self.lock:
            rows = self.conn.execute(
                "SELECT sha256, path, created_at FROM photos WHERE order_id=%s ORDER BY photo_id", (order_id,)
            ).fetchall()
        return [{"sha256": r[0], "path": r[1], "created_at": r[2].isoformat()} for r in rows]

    # --- chat sessions (AI-20): one JSON snapshot per chat (agent/session_store.py)
    def save_session(self, session_id: str, data: dict) -> None:
        with self.lock:
            self.conn.execute(
                "INSERT INTO chat_sessions (session_id, data) VALUES (%s,%s) "
                "ON CONFLICT (session_id) DO UPDATE SET data=EXCLUDED.data, updated_at=now()",
                (session_id, Jsonb(data)),
            )

    def load_session(self, session_id: str) -> dict | None:
        with self.lock:
            row = self.conn.execute("SELECT data FROM chat_sessions WHERE session_id=%s", (session_id,)).fetchone()
        return row[0] if row else None

    def delete_session(self, session_id: str) -> bool:
        with self.lock:
            cur = self.conn.execute("DELETE FROM chat_sessions WHERE session_id=%s", (session_id,))
        return cur.rowcount > 0

    def delete_idle_sessions(self, older_than, keep: list[str] | tuple[str, ...] = ()) -> int:
        """Retention: drop chat_sessions rows not saved since `older_than` (except `keep`, e.g. live sessions)."""
        with self.lock:
            cur = self.conn.execute(
                "DELETE FROM chat_sessions WHERE updated_at < %s AND NOT (session_id = ANY(%s))",
                (older_than, list(keep)),
            )
        return cur.rowcount

    # --- user preferences (AI-25): allowlisted typed values per chat session (agent/memory.py validates)
    def get_preferences(self, session_id: str) -> dict:
        with self.lock:
            rows = self.conn.execute(
                "SELECT key, value FROM user_preferences WHERE session_id=%s ORDER BY key", (session_id,)
            ).fetchall()
        return {k: v for k, v in rows}

    def set_preference(self, session_id: str, key: str, value, source_turn: int | None = None) -> None:
        with self.lock:
            self.conn.execute(
                "INSERT INTO user_preferences (session_id, key, value, source_turn) VALUES (%s,%s,%s,%s) "
                "ON CONFLICT (session_id, key) DO UPDATE SET value=EXCLUDED.value, "
                "source_turn=EXCLUDED.source_turn, updated_at=now()",
                (session_id, key, Jsonb(value), source_turn),
            )

    def delete_preferences(self, session_id: str, key: str | None = None) -> int:
        with self.lock:
            cur = self.conn.execute(
                "DELETE FROM user_preferences WHERE session_id=%s AND (%s::text IS NULL OR key=%s)",
                (session_id, key, key),
            )
        return cur.rowcount

    # --- llm_calls (AI-49): the usage sink. Counts and ids only, never prompt text.
    def insert_llm_call(self, row: dict) -> None:
        """agent.usage sink. Never raises: a lost usage row must not break the LLM call that produced it."""
        if getattr(self, "_closed", False):
            return
        values = [row.get(c) for c in LLM_CALL_COLUMNS]
        try:
            with self.lock:
                self.conn.execute(_INSERT_LLM_CALL, values)
        except Exception as exc:  # noqa: BLE001
            log.warning("llm_calls insert failed: %s", type(exc).__name__)

    def llm_cost(self, order_id: str) -> dict:
        with self.lock:
            r = self.conn.execute(
                "SELECT count(*), coalesce(sum(tokens_in),0), coalesce(sum(tokens_out),0), coalesce(sum(cost_usd),0) "
                "FROM llm_calls WHERE order_id=%s",
                (order_id,),
            ).fetchone()
        return {"calls": r[0], "tokens_in": int(r[1]), "tokens_out": int(r[2]), "cost_usd": float(r[3])}

    def session_usage(self, session_id: str) -> dict:
        """AI-70: one chat session's LLM calls (estimated cost)."""
        with self.lock:
            r = self.conn.execute(
                "SELECT count(*), coalesce(sum(tokens_in),0), coalesce(sum(tokens_out),0), coalesce(sum(cost_usd),0) "
                "FROM llm_calls WHERE session_id=%s",
                (session_id,),
            ).fetchone()
        return {"calls": r[0], "tokens_in": int(r[1]), "tokens_out": int(r[2]), "cost_usd": float(r[3])}

    def llm_usage(self, since) -> list[dict]:
        """AI-70: llm_calls since `since`, grouped by provider/model/purpose. No prompt text exists to leak."""
        with self.lock:
            rows = self.conn.execute(
                "SELECT provider, model, coalesce(purpose, ''), count(*), count(*) FILTER (WHERE ok), "
                "coalesce(sum(tokens_in),0), coalesce(sum(tokens_out),0), coalesce(sum(cost_usd),0), "
                "count(*) FILTER (WHERE fallback), "
                "coalesce(percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms), 0) "
                "FROM llm_calls WHERE created_at >= %s GROUP BY 1, 2, 3 ORDER BY 4 DESC",
                (since,),
            ).fetchall()
        return [
            {
                "provider": r[0],
                "model": r[1],
                "purpose": r[2] or None,
                "calls": r[3],
                "ok_calls": r[4],
                "tokens_in": int(r[5]),
                "tokens_out": int(r[6]),
                "cost_usd": round(float(r[7]), 6),
                "fallback_calls": r[8],
                "p95_latency_ms": round(float(r[9])),
            }
            for r in rows
        ]

    def session_cost(self, session_id: str) -> float:
        """Summed estimated USD of the session's LLM calls stored in this schema."""
        with self.lock:
            r = self.conn.execute(
                "SELECT coalesce(sum(cost_usd),0) FROM llm_calls WHERE session_id=%s", (session_id,)
            ).fetchone()
        return float(r[0])


# Literal state lists so the planner can match the partial indexes of schema step 130 (orders_spend_at,
# orders_checkout_key); tests/test_query_indexes.py keeps them equal to service.SPEND_STATES and the migration.
SPEND_STATE_NAMES = ("PAYMENT_CREATED", "HELD", "INSPECTING", "HUMAN_REVIEW", "CAPTURED", "PARTIAL_CAPTURED")
CHECKOUT_FREE_STATES = ("DENIED", "PAYMENT_FAILED")  # their reservation is released or expired
RECENT_SPEND = (
    "SELECT coalesce(sum((data ->> 'total')::numeric) FILTER (WHERE spend_at >= %s), 0), "
    "coalesce(sum((data ->> 'total')::numeric), 0) FROM orders "
    "WHERE state IN ('PAYMENT_CREATED', 'HELD', 'INSPECTING', 'HUMAN_REVIEW', 'CAPTURED', 'PARTIAL_CAPTURED') "
    "AND spend_at >= %s"
)
CHECKOUT_IN_USE = (
    "SELECT data FROM orders WHERE state NOT IN ('DENIED', 'PAYMENT_FAILED') "
    "AND data ->> 'merchant_id' = %s AND data ->> 'checkout_id' = %s ORDER BY order_id LIMIT 1"
)

LLM_CALL_COLUMNS = (
    "provider",
    "model",
    "kind",
    "purpose",
    "session_id",
    "order_id",
    "tokens_in",
    "tokens_out",
    "tokens_cached",
    "tokens_thought",
    "latency_ms",
    "finish_reason",
    "ok",
    "error_kind",
    "fallback",
    "prompt_sha",
    "cost_usd",
)
_INSERT_LLM_CALL = sql.SQL("INSERT INTO llm_calls ({}) VALUES ({})").format(
    sql.SQL(", ").join(map(sql.Identifier, LLM_CALL_COLUMNS)),
    sql.SQL(", ").join(sql.Placeholder() * len(LLM_CALL_COLUMNS)),
)


def _rollback(conn: psycopg.Connection) -> None:
    """Undo an open transaction after an error (a DB error or one raised by the caller's code)."""
    if conn.closed or conn.broken:
        return  # nothing to undo; DB.conn reconnects on next use
    try:
        conn.execute("ROLLBACK")
    except psycopg.Error:
        pass
