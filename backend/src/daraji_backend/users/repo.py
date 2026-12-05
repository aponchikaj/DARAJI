"""SQL for the user platform tables (schema steps 140-200). Same connection, lock and style as orchestrator/db.py.

Ownership is enforced here, in SQL: every per-user read or write carries `user_id = %s`, so a row of another user
is simply not found (the routes answer 404, never 403, and never reveal that it exists).
Values are always bound parameters; the only text spliced into SQL is module constants (column lists) and
column names picked from fixed allowlists.
"""

from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from daraji_backend.contracts import OrderState as S
from daraji_backend.orchestrator.db import DB

SHARED_SESSIONS = frozenset({"demo"})  # default chat session of the anonymous demo (app.ChatIn)

HELD_STATES = (S.HELD.value, S.INSPECTING.value, S.HUMAN_REVIEW.value)  # money authorized and waiting
# money still authorized or being authorized (= service.ACTIVE_PAYMENT_STATES): blocks account deletion
MONEY_STATES = (S.PAYMENT_CREATED.value, *HELD_STATES)
CAPTURED_STATES = (S.CAPTURED.value, S.PARTIAL_CAPTURED.value)
FINISHED_STATES = (S.CAPTURED.value, S.PARTIAL_CAPTURED.value, S.RELEASED.value, S.DENIED.value, S.PAYMENT_FAILED.value)
DISPUTABLE_STATES = (*HELD_STATES, *CAPTURED_STATES)
OPEN_DISPUTE = ("open", "under_review")
RESOLVED_DISPUTE = ("resolved_refund", "resolved_partial", "resolved_capture", "rejected")
TZ = "Asia/Tbilisi"  # "this month" for the dashboard

PROFILE_COLS = (
    "user_id, email, full_name, phone, locale, role, default_max_amount, default_auto_approve_limit, "
    "default_auto_refund_limit, created_at, deleted_at"
)
PROFILE_WRITABLE = (
    "full_name",
    "phone",
    "locale",
    "default_max_amount",
    "default_auto_approve_limit",
    "default_auto_refund_limit",
)
ADDRESS_COLS = "id, label, recipient, phone, city, line1, line2, postal_code, is_default, created_at, updated_at"
ADDRESS_WRITABLE = ("label", "recipient", "phone", "city", "line1", "line2", "postal_code")
PM_COLS = "id, provider, brand, last4, exp_month, exp_year, is_default, created_at"
NOTIFICATION_COLS = "id, kind, title, body, order_id, link, read_at, created_at"
WATCH_COLS = "id, merchant_id, product_id, title, target_price, last_price, notified_at, created_at, updated_at"
DISPUTE_COLS = (
    "d.id, d.order_id, d.user_id, d.reason, d.description, d.status, d.resolution_note, d.resolved_by, "
    "d.resolved_at, d.created_at, d.updated_at"
)
TICKET_COLS = "id, user_id, subject, category, order_id, status, priority, email, created_at, updated_at"
REVIEW_COLS = "id, merchant_id, order_id, rating, comment, hidden, created_at"
DEFAULT_TABLES = {"addresses": ADDRESS_COLS, "payment_methods": PM_COLS}


class Conflict(Exception):
    """A uniqueness rule refused the write (one default, one open dispute, one review per order...)."""


class BadCursor(ValueError):
    pass


class _NotFound(Exception):
    pass


# --- cursor paging: opaque base64url of [sort value (ISO time), id] -----------------------------------


def encode_cursor(ts: datetime, key: Any) -> str:
    raw = json.dumps([ts.isoformat(), str(key)], separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str | None) -> tuple[datetime, str] | None:
    if not cursor:
        return None
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        ts, key = json.loads(raw)
        parsed = datetime.fromisoformat(ts)
    except (ValueError, TypeError, binascii.Error) as exc:
        raise BadCursor("invalid cursor") from exc
    if parsed.tzinfo is None:
        raise BadCursor("invalid cursor")
    return parsed, str(key)


def page(rows: list[dict], limit: int, ts_col: str, key_col: str) -> tuple[list[dict], str | None]:
    """rows were fetched with limit + 1: the extra row only says there is a next page."""
    if len(rows) <= limit:
        return rows, None
    rows = rows[:limit]
    return rows, encode_cursor(rows[-1][ts_col], rows[-1][key_col])


def _keyset(cursor: str | None, ts_col: str, key_col: str, key_cast: str, args: list) -> str:
    """Keyset condition for ORDER BY ts DESC, key DESC (column names are constants of this module)."""
    c = decode_cursor(cursor)
    if not c:
        return ""
    if key_cast == "uuid":
        try:
            UUID(c[1])
        except ValueError as exc:
            raise BadCursor("invalid cursor") from exc
    args.extend(c)
    return f" AND ({ts_col}, {key_col}) < (%s::timestamptz, %s::{key_cast})"


class UsersRepo:
    def __init__(self, db: DB):
        self.db = db

    # --- helpers
    def _all(self, query: str, args: Sequence | dict = ()) -> list[dict]:
        with self.db.lock:
            cur = self.db.conn.cursor(row_factory=dict_row)
            return cur.execute(query, args).fetchall()

    def _one(self, query: str, args: Sequence | dict = ()) -> dict | None:
        with self.db.lock:
            cur = self.db.conn.cursor(row_factory=dict_row)
            return cur.execute(query, args).fetchone()

    def _count(self, query: str, args: Sequence | dict = ()) -> int:
        with self.db.lock:
            return self.db.conn.execute(query, args).rowcount

    # =================================================================== profiles

    def ensure_profile(self, user_id: UUID, email: str | None, full_name: str | None, locale: str | None) -> dict:
        """Create the profile on the first authenticated call (token claims are initial values only) and return it.

        Later calls only keep `email` equal to the token's (Supabase owns the address). The role is never taken
        from the token: a new profile is always 'user'. One statement.
        """
        full_name = (full_name or "").strip()[:200] or None
        locale = locale if locale in ("ka", "en") else "ka"
        email = email[:320] if email else None
        return self._one(
            f"""
            WITH ins AS (
                INSERT INTO profiles (user_id, email, full_name, locale) VALUES (%(u)s, %(e)s, %(n)s, %(l)s)
                ON CONFLICT (user_id) DO UPDATE SET email = EXCLUDED.email, updated_at = now()
                    WHERE profiles.email IS DISTINCT FROM EXCLUDED.email AND EXCLUDED.email IS NOT NULL
                RETURNING {PROFILE_COLS}
            )
            SELECT * FROM ins
            UNION ALL
            SELECT {PROFILE_COLS} FROM profiles WHERE user_id = %(u)s AND NOT EXISTS (SELECT 1 FROM ins)
            """,
            {"u": user_id, "e": email, "n": full_name, "l": locale},
        )

    def get_profile(self, user_id: UUID) -> dict | None:
        return self._one(f"SELECT {PROFILE_COLS} FROM profiles WHERE user_id = %s", (user_id,))

    def update_profile(self, user_id: UUID, fields: dict) -> dict | None:
        cols = [c for c in PROFILE_WRITABLE if c in fields]  # role is never writable here
        if not cols:
            return self.get_profile(user_id)
        sets = ", ".join(f"{c} = %s" for c in cols)
        return self._one(
            f"UPDATE profiles SET {sets}, updated_at = now() WHERE user_id = %s RETURNING {PROFILE_COLS}",
            [*(fields[c] for c in cols), user_id],
        )

    def set_role(self, user_id: UUID, role: str) -> dict | None:
        return self._one(
            f"UPDATE profiles SET role = %s, updated_at = now() WHERE user_id = %s RETURNING {PROFILE_COLS}",
            (role, user_id),
        )

    def list_profiles(self, q: str | None, limit: int, cursor: str | None) -> tuple[list[dict], str | None]:
        args: list = []
        where = "TRUE"
        if q:
            pattern = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            where = "(lower(email) LIKE lower(%s) OR full_name ILIKE %s)"
            args += [pattern, pattern]
        where += _keyset(cursor, "created_at", "user_id", "uuid", args)
        args.append(limit + 1)
        rows = self._all(
            f"SELECT {PROFILE_COLS} FROM profiles WHERE {where} ORDER BY created_at DESC, user_id DESC LIMIT %s", args
        )
        return page(rows, limit, "created_at", "user_id")

    # =================================================================== ownership

    def claim_session(self, user_id: UUID, session_id: str) -> dict:
        """Link the anonymous rows of one chat session to `user_id`: the chat itself, the mandates it proposed
        (data.mandate_id and every mandate_draft event in its turn log) and their orders.

        Only rows without an owner change. A session that already belongs to someone else links nothing.
        One statement (data-modifying CTEs): atomic, one round trip.
        """
        if session_id in SHARED_SESSIONS:  # every anonymous visitor shares it: claiming would take their orders
            return {"mandates": 0, "orders": 0, "chats": 0}
        row = self._one(
            """
            WITH s AS (
                SELECT session_id, data FROM chat_sessions
                WHERE session_id = %(s)s AND (user_id IS NULL OR user_id = %(u)s)
                FOR UPDATE
            ), chats AS (
                UPDATE chat_sessions c SET user_id = %(u)s FROM s
                WHERE c.session_id = s.session_id AND c.user_id IS NULL
                RETURNING 1
            ), ids AS (
                SELECT s.data ->> 'mandate_id' AS mandate_id FROM s
                UNION
                SELECT e ->> 'mandate_id' FROM s,
                    jsonb_array_elements(CASE WHEN jsonb_typeof(s.data -> 'turn_log') = 'array'
                        THEN s.data -> 'turn_log' ELSE '[]'::jsonb END) t,
                    jsonb_array_elements(CASE WHEN jsonb_typeof(t -> 'events') = 'array'
                        THEN t -> 'events' ELSE '[]'::jsonb END) e
                WHERE e ->> 'type' = 'mandate_draft'
            ), m AS (
                UPDATE mandates SET user_id = %(u)s
                WHERE user_id IS NULL AND mandate_id IN (SELECT mandate_id FROM ids WHERE mandate_id IS NOT NULL)
                RETURNING mandate_id
            ), o AS (
                UPDATE orders SET user_id = %(u)s
                WHERE user_id IS NULL AND mandate_id IN (
                    SELECT mandate_id FROM m
                    UNION
                    SELECT mm.mandate_id FROM mandates mm JOIN ids ON ids.mandate_id = mm.mandate_id
                    WHERE mm.user_id = %(u)s
                )
                RETURNING 1
            )
            SELECT (SELECT count(*) FROM m) AS mandates, (SELECT count(*) FROM o) AS orders,
                   (SELECT count(*) FROM chats) AS chats
            """,
            {"s": session_id, "u": user_id},
        )
        return {k: int(row[k]) for k in ("mandates", "orders", "chats")}

    def claim_mandate(self, user_id: UUID, mandate_id: str) -> bool:
        """A mandate created by a signed-in caller (POST /api/mandates with a Bearer token). Unowned rows only."""
        return bool(
            self._count(
                "UPDATE mandates SET user_id = %s WHERE mandate_id = %s AND user_id IS NULL", (user_id, mandate_id)
            )
        )

    def owned_order(self, user_id: UUID, order_id: str) -> dict | None:
        return self._one(
            "SELECT order_id, state, data FROM orders WHERE order_id = %s AND user_id = %s", (order_id, user_id)
        )

    # =================================================================== my orders, mandates, chats

    def list_orders(
        self, user_id: UUID, state: str | None, limit: int, cursor: str | None
    ) -> tuple[list[dict], str | None]:
        args: list = [user_id]
        where = "user_id = %s"
        if state:
            where += " AND state = %s"
            args.append(state)
        where += _keyset(cursor, "created_at", "order_id", "text", args)
        args.append(limit + 1)
        rows = self._all(
            f"SELECT order_id, created_at, data FROM orders WHERE {where} "
            "ORDER BY created_at DESC, order_id DESC LIMIT %s",
            args,
        )
        return page(rows, limit, "created_at", "order_id")

    def list_mandates(
        self, user_id: UUID, status: str | None, limit: int, cursor: str | None
    ) -> tuple[list[dict], str | None]:
        args: list = [user_id]
        where = "user_id = %s"
        if status:
            where += " AND status = %s"
            args.append(status)
        where += _keyset(cursor, "created_at", "mandate_id", "text", args)
        args.append(limit + 1)
        rows = self._all(
            f"SELECT mandate_id, created_at, data FROM mandates WHERE {where} "
            "ORDER BY created_at DESC, mandate_id DESC LIMIT %s",
            args,
        )
        return page(rows, limit, "created_at", "mandate_id")

    def list_conversations(self, user_id: UUID, limit: int, cursor: str | None) -> tuple[list[dict], str | None]:
        """Title = the first user message (80 chars); message_count = user messages + agent replies in the history."""
        args: list = [user_id]
        where = "user_id = %s" + _keyset(cursor, "updated_at", "session_id", "text", args)
        args.append(limit + 1)
        rows = self._all(
            f"""
            SELECT session_id, updated_at,
                   left(coalesce(CASE WHEN jsonb_typeof(data -> 'turn_log') = 'array'
                                      THEN data -> 'turn_log' -> 0 ->> 'user' END, ''), 80) AS title,
                   2 * CASE WHEN jsonb_typeof(data -> 'turn_log') = 'array'
                            THEN jsonb_array_length(data -> 'turn_log') ELSE 0 END AS message_count
            FROM chat_sessions WHERE {where}
            ORDER BY updated_at DESC, session_id DESC LIMIT %s
            """,
            args,
        )
        return page(rows, limit, "updated_at", "session_id")

    def dashboard(self, user_id: UUID) -> dict:
        row = self._one(
            """
            SELECT
              (SELECT coalesce(sum((data ->> 'total')::numeric), 0) FROM orders
                 WHERE user_id = %(u)s AND state = ANY(%(held)s)) AS held_amount,
              (SELECT coalesce(sum(coalesce((data ->> 'confirmed_amount')::numeric, (data ->> 'total')::numeric)), 0)
                 FROM orders WHERE user_id = %(u)s AND state = ANY(%(captured)s)
                 AND updated_at >= (date_trunc('month', now() AT TIME ZONE %(tz)s) AT TIME ZONE %(tz)s))
                 AS spent_this_month,
              (SELECT coalesce(jsonb_object_agg(state, n), '{}'::jsonb) FROM
                 (SELECT state, count(*) AS n FROM orders WHERE user_id = %(u)s GROUP BY state) x) AS orders_by_state,
              (SELECT count(*) FROM notifications WHERE user_id = %(u)s AND read_at IS NULL) AS unread_notifications,
              (SELECT count(*) FROM disputes WHERE user_id = %(u)s AND status = ANY(%(open)s)) AS open_disputes,
              (SELECT count(*) FROM support_tickets WHERE user_id = %(u)s AND status <> 'closed') AS open_tickets
            """,
            {
                "u": user_id,
                "held": list(HELD_STATES),
                "captured": list(CAPTURED_STATES),
                "tz": TZ,
                "open": list(OPEN_DISPUTE),
            },
        )
        by_state = {k: int(v) for k, v in (row["orders_by_state"] or {}).items()}
        active = sum(n for st, n in by_state.items() if st not in FINISHED_STATES)
        return {
            "held_amount": round(float(row["held_amount"]), 2),
            "spent_this_month": round(float(row["spent_this_month"]), 2),
            "active_orders": active,
            "orders_by_state": by_state,
            "unread_notifications": int(row["unread_notifications"]),
            "open_disputes": int(row["open_disputes"]),
            "open_tickets": int(row["open_tickets"]),
        }

    # =================================================================== privacy

    def has_money_held(self, user_id: UUID) -> bool:
        row = self._one(
            "SELECT EXISTS (SELECT 1 FROM orders WHERE user_id = %s AND state = ANY(%s)) AS held",
            (user_id, list(MONEY_STATES)),
        )
        return bool(row["held"])

    def request_delete(self, user_id: UUID) -> dict:
        """Pending deletion request; asking again returns the pending one (partial unique index)."""
        return self._one(
            """
            WITH ins AS (
                INSERT INTO data_requests (user_id, kind) VALUES (%(u)s, 'delete')
                ON CONFLICT (user_id) WHERE kind = 'delete' AND status = 'pending' DO NOTHING
                RETURNING id, kind, status, created_at, done_at
            )
            SELECT * FROM ins
            UNION ALL
            SELECT id, kind, status, created_at, done_at FROM data_requests
            WHERE user_id = %(u)s AND kind = 'delete' AND status = 'pending' AND NOT EXISTS (SELECT 1 FROM ins)
            """,
            {"u": user_id},
        )

    def record_export(self, user_id: UUID) -> dict:
        return self._one(
            "INSERT INTO data_requests (user_id, kind, status, done_at) VALUES (%s, 'export', 'done', now()) "
            "RETURNING id, kind, status, created_at, done_at",
            (user_id,),
        )

    def export(self, user_id: UUID) -> dict:
        """Every row this user owns, by table. Chats: the visible history (turn log), not provider internals."""
        u = (user_id,)
        tickets = self._all(f"SELECT {TICKET_COLS} FROM support_tickets WHERE user_id = %s ORDER BY created_at", u)
        messages = self._all(
            "SELECT m.ticket_id, m.id, m.author_role, m.body, m.created_at FROM ticket_messages m "
            "JOIN support_tickets t ON t.id = m.ticket_id WHERE t.user_id = %s ORDER BY m.created_at, m.id",
            u,
        )
        by_ticket: dict = {}
        for m in messages:
            by_ticket.setdefault(m.pop("ticket_id"), []).append(m)
        for t in tickets:
            t["messages"] = by_ticket.get(t["id"], [])
        return {
            "profile": self.get_profile(user_id),
            "addresses": self._all(f"SELECT {ADDRESS_COLS} FROM addresses WHERE user_id = %s ORDER BY created_at", u),
            "payment_methods": self._all(
                f"SELECT {PM_COLS} FROM payment_methods WHERE user_id = %s ORDER BY created_at", u
            ),
            "notifications": self._all(
                f"SELECT {NOTIFICATION_COLS} FROM notifications WHERE user_id = %s ORDER BY created_at", u
            ),
            "notification_settings": self._all(
                "SELECT kind, channel, enabled, updated_at FROM notification_settings WHERE user_id = %s "
                "ORDER BY kind, channel",
                u,
            ),
            "watchlist": self._all(f"SELECT {WATCH_COLS} FROM watchlist WHERE user_id = %s ORDER BY created_at", u),
            "disputes": self._all(
                f"SELECT {DISPUTE_COLS} FROM disputes d WHERE d.user_id = %s ORDER BY d.created_at", u
            ),
            "tickets": tickets,
            "reviews": self._all(
                f"SELECT {REVIEW_COLS} FROM merchant_reviews WHERE user_id = %s ORDER BY created_at", u
            ),
            "consents": self._all(
                "SELECT kind, version, granted, created_at, updated_at FROM consents WHERE user_id = %s "
                "ORDER BY kind, version",
                u,
            ),
            "data_requests": self._all(
                "SELECT id, kind, status, created_at, done_at FROM data_requests WHERE user_id = %s ORDER BY created_at",
                u,
            ),
            "mandates": [
                r["data"]
                for r in self._all("SELECT data FROM mandates WHERE user_id = %s ORDER BY created_at, mandate_id", u)
            ],
            "orders": [
                r["data"]
                for r in self._all("SELECT data FROM orders WHERE user_id = %s ORDER BY created_at, order_id", u)
            ],
            "conversations": self._all(
                "SELECT session_id, created_at, updated_at, coalesce(data -> 'turn_log', '[]'::jsonb) AS turn_log "
                "FROM chat_sessions WHERE user_id = %s ORDER BY created_at",
                u,
            ),
        }

    def list_consents(self, user_id: UUID) -> list[dict]:
        return self._all(
            "SELECT kind, version, granted, updated_at FROM consents WHERE user_id = %s ORDER BY kind, version",
            (user_id,),
        )

    def set_consent(self, user_id: UUID, kind: str, version: str, granted: bool, ip: str | None) -> dict:
        return self._one(
            "INSERT INTO consents (user_id, kind, version, granted, ip) VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (user_id, kind, version) DO UPDATE SET granted = EXCLUDED.granted, ip = EXCLUDED.ip, "
            "updated_at = now() RETURNING kind, version, granted, updated_at",
            (user_id, kind, version, granted, (ip or "")[:64] or None),
        )

    # =================================================================== addresses

    def list_addresses(self, user_id: UUID, limit: int, cursor: str | None) -> tuple[list[dict], str | None]:
        args: list = [user_id]
        where = "user_id = %s" + _keyset(cursor, "created_at", "id", "uuid", args)
        args.append(limit + 1)
        rows = self._all(
            f"SELECT {ADDRESS_COLS} FROM addresses WHERE {where} ORDER BY created_at DESC, id DESC LIMIT %s", args
        )
        return page(rows, limit, "created_at", "id")

    def add_address(self, user_id: UUID, a: dict) -> dict:
        """The first address becomes the default; is_default=true moves the default here."""
        with self.db.transaction():
            if a.get("is_default"):
                self.db.conn.execute(
                    "UPDATE addresses SET is_default = false, updated_at = now() WHERE user_id = %s AND is_default",
                    (user_id,),
                )
            return self._one(
                f"""
                INSERT INTO addresses (user_id, label, recipient, phone, city, line1, line2, postal_code, is_default)
                VALUES (%(u)s, %(label)s, %(recipient)s, %(phone)s, %(city)s, %(line1)s, %(line2)s, %(postal_code)s,
                        %(is_default)s OR NOT EXISTS (SELECT 1 FROM addresses WHERE user_id = %(u)s AND is_default))
                RETURNING {ADDRESS_COLS}
                """,
                {"u": user_id, **a},
            )

    def update_address(self, user_id: UUID, address_id: UUID, fields: dict) -> dict | None:
        cols = [c for c in ADDRESS_WRITABLE if c in fields]
        if not cols:
            return self._one(
                f"SELECT {ADDRESS_COLS} FROM addresses WHERE id = %s AND user_id = %s", (address_id, user_id)
            )
        sets = ", ".join(f"{c} = %s" for c in cols)
        return self._one(
            f"UPDATE addresses SET {sets}, updated_at = now() WHERE id = %s AND user_id = %s RETURNING {ADDRESS_COLS}",
            [*(fields[c] for c in cols), address_id, user_id],
        )

    def delete_address(self, user_id: UUID, address_id: UUID) -> bool:
        return bool(self._count("DELETE FROM addresses WHERE id = %s AND user_id = %s", (address_id, user_id)))

    def _set_default(self, table: str, user_id: UUID, row_id: UUID) -> dict | None:
        """Two statements in one transaction: the partial unique index is checked row by row, so the old default
        is cleared first. A row of another user matches nothing and the clear is rolled back."""
        cols = DEFAULT_TABLES[table]  # table is one of two constants
        try:
            with self.db.transaction():
                self.db.conn.execute(
                    f"UPDATE {table} SET is_default = false, updated_at = now() "
                    "WHERE user_id = %s AND is_default AND id <> %s",
                    (user_id, row_id),
                )
                row = self._one(
                    f"UPDATE {table} SET is_default = true, updated_at = now() WHERE id = %s AND user_id = %s "
                    f"RETURNING {cols}",
                    (row_id, user_id),
                )
                if row is None:
                    raise _NotFound
                return row
        except _NotFound:
            return None

    def set_default_address(self, user_id: UUID, address_id: UUID) -> dict | None:
        return self._set_default("addresses", user_id, address_id)

    # =================================================================== payment methods

    def list_payment_methods(self, user_id: UUID, limit: int, cursor: str | None) -> tuple[list[dict], str | None]:
        args: list = [user_id]
        where = "user_id = %s" + _keyset(cursor, "created_at", "id", "uuid", args)
        args.append(limit + 1)
        rows = self._all(
            f"SELECT {PM_COLS} FROM payment_methods WHERE {where} ORDER BY created_at DESC, id DESC LIMIT %s", args
        )
        return page(rows, limit, "created_at", "id")

    def add_payment_method(self, user_id: UUID, pm: dict) -> dict:
        with self.db.transaction():
            if pm.get("is_default"):
                self.db.conn.execute(
                    "UPDATE payment_methods SET is_default = false, updated_at = now() "
                    "WHERE user_id = %s AND is_default",
                    (user_id,),
                )
            return self._one(
                f"""
                INSERT INTO payment_methods (user_id, brand, last4, exp_month, exp_year, is_default)
                VALUES (%(u)s, %(brand)s, %(last4)s, %(exp_month)s, %(exp_year)s,
                        %(is_default)s OR NOT EXISTS (
                            SELECT 1 FROM payment_methods WHERE user_id = %(u)s AND is_default))
                RETURNING {PM_COLS}
                """,
                {"u": user_id, **pm},
            )

    def delete_payment_method(self, user_id: UUID, pm_id: UUID) -> bool:
        return bool(self._count("DELETE FROM payment_methods WHERE id = %s AND user_id = %s", (pm_id, user_id)))

    def set_default_payment_method(self, user_id: UUID, pm_id: UUID) -> dict | None:
        return self._set_default("payment_methods", user_id, pm_id)

    # =================================================================== notifications

    def list_notifications(
        self, user_id: UUID, unread: bool, limit: int, cursor: str | None
    ) -> tuple[list[dict], str | None]:
        args: list = [user_id]
        where = "user_id = %s" + (" AND read_at IS NULL" if unread else "")
        where += _keyset(cursor, "created_at", "id", "uuid", args)
        args.append(limit + 1)
        rows = self._all(
            f"SELECT {NOTIFICATION_COLS} FROM notifications WHERE {where} ORDER BY created_at DESC, id DESC LIMIT %s",
            args,
        )
        return page(rows, limit, "created_at", "id")

    def read_notification(self, user_id: UUID, notification_id: UUID) -> dict | None:
        return self._one(
            f"UPDATE notifications SET read_at = coalesce(read_at, now()) WHERE id = %s AND user_id = %s "
            f"RETURNING {NOTIFICATION_COLS}",
            (notification_id, user_id),
        )

    def read_all_notifications(self, user_id: UUID) -> int:
        return self._count(
            "UPDATE notifications SET read_at = now() WHERE user_id = %s AND read_at IS NULL", (user_id,)
        )

    def notification_settings(self, user_id: UUID) -> dict[tuple[str, str], bool]:
        rows = self._all("SELECT kind, channel, enabled FROM notification_settings WHERE user_id = %s", (user_id,))
        return {(r["kind"], r["channel"]): r["enabled"] for r in rows}

    def set_notification_settings(self, user_id: UUID, items: list[dict]) -> None:
        if not items:
            return
        with self.db.transaction():
            for it in items:
                self.db.conn.execute(
                    "INSERT INTO notification_settings (user_id, kind, channel, enabled) VALUES (%s, %s, %s, %s) "
                    "ON CONFLICT (user_id, kind, channel) DO UPDATE SET enabled = EXCLUDED.enabled, updated_at = now()",
                    (user_id, it["kind"], it["channel"], it["enabled"]),
                )

    def notify_user(
        self,
        user_id: UUID,
        kind: str,
        title: dict[str, str],
        body: dict[str, str],
        order_id: str | None = None,
        link: str | None = None,
    ) -> bool:
        """In-app notification in the user's language, unless they switched this kind off. One statement."""
        return bool(
            self._count(
                """
                INSERT INTO notifications (user_id, kind, title, body, order_id, link)
                SELECT p.user_id, %(k)s,
                       CASE p.locale WHEN 'en' THEN %(te)s ELSE %(tk)s END,
                       CASE p.locale WHEN 'en' THEN %(be)s ELSE %(bk)s END, %(o)s, %(l)s
                FROM profiles p
                WHERE p.user_id = %(u)s AND p.deleted_at IS NULL AND NOT EXISTS (
                    SELECT 1 FROM notification_settings ns
                    WHERE ns.user_id = p.user_id AND ns.kind = %(k)s AND ns.channel = 'in_app' AND NOT ns.enabled)
                """,
                {
                    "u": user_id,
                    "k": kind,
                    "te": title["en"],
                    "tk": title["ka"],
                    "be": body["en"],
                    "bk": body["ka"],
                    "o": order_id,
                    "l": link,
                },
            )
        )

    def notify_order_owner(
        self, order_id: str, kind: str, title: dict[str, str], body: dict[str, str], link: str
    ) -> bool:
        """The order's owner gets the notification; an anonymous order (user_id null) inserts nothing."""
        return bool(
            self._count(
                """
                INSERT INTO notifications (user_id, kind, title, body, order_id, link)
                SELECT o.user_id, %(k)s,
                       CASE p.locale WHEN 'en' THEN %(te)s ELSE %(tk)s END,
                       CASE p.locale WHEN 'en' THEN %(be)s ELSE %(bk)s END, o.order_id, %(l)s
                FROM orders o JOIN profiles p ON p.user_id = o.user_id
                WHERE o.order_id = %(o)s AND p.deleted_at IS NULL AND NOT EXISTS (
                    SELECT 1 FROM notification_settings ns
                    WHERE ns.user_id = o.user_id AND ns.kind = %(k)s AND ns.channel = 'in_app' AND NOT ns.enabled)
                """,
                {
                    "k": kind,
                    "te": title["en"],
                    "tk": title["ka"],
                    "be": body["en"],
                    "bk": body["ka"],
                    "o": order_id,
                    "l": link,
                },
            )
        )

    # =================================================================== watchlist

    def list_watchlist(self, user_id: UUID, limit: int, cursor: str | None) -> tuple[list[dict], str | None]:
        args: list = [user_id]
        where = "user_id = %s" + _keyset(cursor, "created_at", "id", "uuid", args)
        args.append(limit + 1)
        rows = self._all(
            f"SELECT {WATCH_COLS} FROM watchlist WHERE {where} ORDER BY created_at DESC, id DESC LIMIT %s", args
        )
        return page(rows, limit, "created_at", "id")

    def add_watch(self, user_id: UUID, merchant_id: str, product_id: str, title: str, target, price) -> dict:
        try:
            return self._one(
                f"INSERT INTO watchlist (user_id, merchant_id, product_id, title, target_price, last_price) "
                f"VALUES (%s, %s, %s, %s, %s, %s) RETURNING {WATCH_COLS}",
                (user_id, merchant_id, product_id, title[:300], target, price),
            )
        except psycopg.errors.UniqueViolation as exc:
            raise Conflict("already on the watchlist") from exc

    def update_watch(self, user_id: UUID, watch_id: UUID, target) -> dict | None:
        return self._one(
            f"UPDATE watchlist SET target_price = %s, notified_at = NULL, updated_at = now() "
            f"WHERE id = %s AND user_id = %s RETURNING {WATCH_COLS}",
            (target, watch_id, user_id),
        )

    def delete_watch(self, user_id: UUID, watch_id: UUID) -> bool:
        return bool(self._count("DELETE FROM watchlist WHERE id = %s AND user_id = %s", (watch_id, user_id)))

    # =================================================================== disputes

    def list_disputes(
        self, user_id: UUID | None, status: str | None, limit: int, cursor: str | None
    ) -> tuple[list[dict], str | None]:
        """user_id None = every user's (operator queue)."""
        args: list = []
        where = "TRUE"
        if user_id is not None:
            where += " AND d.user_id = %s"
            args.append(user_id)
        if status:
            where += " AND d.status = %s"
            args.append(status)
        where += _keyset(cursor, "d.created_at", "d.id", "uuid", args)
        args.append(limit + 1)
        rows = self._all(
            f"SELECT {DISPUTE_COLS}, p.email AS user_email FROM disputes d "
            f"LEFT JOIN profiles p ON p.user_id = d.user_id "
            f"WHERE {where} ORDER BY d.created_at DESC, d.id DESC LIMIT %s",
            args,
        )
        return page(rows, limit, "created_at", "id")

    def get_dispute(self, dispute_id: UUID, user_id: UUID | None = None) -> dict | None:
        args: list = [dispute_id]
        owner = ""
        if user_id is not None:
            owner = " AND d.user_id = %s"
            args.append(user_id)
        return self._one(
            f"SELECT {DISPUTE_COLS}, p.email AS user_email FROM disputes d "
            f"LEFT JOIN profiles p ON p.user_id = d.user_id WHERE d.id = %s{owner}",
            args,
        )

    def open_dispute(self, user_id: UUID, order_id: str, reason: str, description: str) -> dict:
        """Insert + audit entry `dispute_opened` in one transaction. Money is not touched."""
        try:
            with self.db.transaction():
                row = self._one(
                    f"INSERT INTO disputes AS d (order_id, user_id, reason, description) VALUES (%s, %s, %s, %s) "
                    f"RETURNING {DISPUTE_COLS}",
                    (order_id, user_id, reason, description),
                )
                self.db.audit.append(
                    order_id, "human", "dispute_opened", {"dispute_id": str(row["id"]), "reason": reason}
                )
                return row
        except psycopg.errors.UniqueViolation as exc:
            raise Conflict("an open dispute already exists for this order") from exc

    def cancel_dispute(self, user_id: UUID, dispute_id: UUID) -> dict | None:
        """Only the owner, only while open/under review. None = not found or not cancellable (caller tells apart)."""
        with self.db.transaction():
            row = self._one(
                f"UPDATE disputes AS d SET status = 'cancelled', updated_at = now() "
                f"WHERE d.id = %s AND d.user_id = %s AND d.status = ANY(%s) RETURNING {DISPUTE_COLS}",
                (dispute_id, user_id, list(OPEN_DISPUTE)),
            )
            if row:
                self.db.audit.append(row["order_id"], "human", "dispute_cancelled", {"dispute_id": str(dispute_id)})
            return row

    def set_dispute_status(self, dispute_id: UUID, status: str, note: str | None, operator: UUID) -> dict | None:
        """Operator bookkeeping. Only open/under_review disputes move. Money actions stay on the human console."""
        resolved = status in RESOLVED_DISPUTE
        with self.db.transaction():
            row = self._one(
                f"""
                UPDATE disputes AS d SET status = %(st)s, resolution_note = coalesce(%(note)s, d.resolution_note),
                    resolved_by = CASE WHEN %(res)s THEN %(op)s::uuid ELSE d.resolved_by END,
                    resolved_at = CASE WHEN %(res)s THEN now() ELSE NULL END, updated_at = now()
                WHERE d.id = %(id)s AND d.status = ANY(%(open)s)
                RETURNING {DISPUTE_COLS}
                """,
                {
                    "st": status,
                    "note": note,
                    "res": resolved,
                    "op": operator,
                    "id": dispute_id,
                    "open": list(OPEN_DISPUTE),
                },
            )
            if row:
                self.db.audit.append(
                    row["order_id"],
                    "human",
                    "dispute_status",
                    {"dispute_id": str(dispute_id), "status": status, "operator": str(operator)},
                )
            return row

    # =================================================================== support

    def list_tickets(
        self, user_id: UUID | None, status: str | None, limit: int, cursor: str | None
    ) -> tuple[list[dict], str | None]:
        args: list = []
        where = "TRUE"
        if user_id is not None:
            where += " AND user_id = %s"
            args.append(user_id)
        if status:
            where += " AND status = %s"
            args.append(status)
        where += _keyset(cursor, "updated_at", "id", "uuid", args)
        args.append(limit + 1)
        rows = self._all(
            f"SELECT {TICKET_COLS} FROM support_tickets WHERE {where} ORDER BY updated_at DESC, id DESC LIMIT %s",
            args,
        )
        return page(rows, limit, "updated_at", "id")

    def get_ticket(self, ticket_id: UUID, user_id: UUID | None = None) -> dict | None:
        args: list = [ticket_id]
        owner = ""
        if user_id is not None:
            owner = " AND user_id = %s"
            args.append(user_id)
        t = self._one(f"SELECT {TICKET_COLS} FROM support_tickets WHERE id = %s{owner}", args)
        if t:
            t["messages"] = self._all(
                "SELECT id, author_role, body, created_at FROM ticket_messages WHERE ticket_id = %s "
                "ORDER BY created_at, id",
                (ticket_id,),
            )
        return t

    def create_ticket(
        self,
        user_id: UUID | None,
        email: str | None,
        subject: str,
        category: str,
        body: str,
        order_id: str | None,
    ) -> dict:
        with self.db.transaction():
            t = self._one(
                f"INSERT INTO support_tickets (user_id, email, subject, category, order_id) "
                f"VALUES (%s, %s, %s, %s, %s) RETURNING {TICKET_COLS}",
                (user_id, email, subject, category, order_id),
            )
            self.db.conn.execute(
                "INSERT INTO ticket_messages (ticket_id, author_user_id, author_role, body) VALUES (%s, %s, 'user', %s)",
                (t["id"], user_id, body),
            )
        return t

    def add_message(self, ticket_id: UUID, author: UUID, role: str, body: str, new_status: str) -> dict | None:
        """Append a message and set the ticket status (user -> waiting_support, operator -> waiting_user).
        The owner check (user side) happens before; a closed ticket takes no message (None)."""
        with self.db.transaction():
            t = self._one(
                "UPDATE support_tickets SET status = %s, updated_at = now() WHERE id = %s AND status <> 'closed' "
                "RETURNING id, user_id",
                (new_status, ticket_id),
            )
            if not t:
                return None
            msg = self._one(
                "INSERT INTO ticket_messages (ticket_id, author_user_id, author_role, body) VALUES (%s, %s, %s, %s) "
                "RETURNING id, author_role, body, created_at",
                (ticket_id, author, role, body),
            )
            msg["ticket_user_id"] = t["user_id"]
            return msg

    def set_ticket_status(self, ticket_id: UUID, status: str, user_id: UUID | None = None) -> dict | None:
        args: list = [status, ticket_id]
        owner = ""
        if user_id is not None:
            owner = " AND user_id = %s"
            args.append(user_id)
        return self._one(
            f"UPDATE support_tickets SET status = %s, updated_at = now() WHERE id = %s{owner} RETURNING {TICKET_COLS}",
            args,
        )

    # =================================================================== reviews and merchant trust

    def add_review(self, user_id: UUID, order_id: str, merchant_id: str, rating: int, comment: str | None) -> dict:
        try:
            return self._one(
                f"INSERT INTO merchant_reviews (merchant_id, order_id, user_id, rating, comment) "
                f"VALUES (%s, %s, %s, %s, %s) RETURNING {REVIEW_COLS}",
                (merchant_id, order_id, user_id, rating, comment),
            )
        except psycopg.errors.UniqueViolation as exc:
            raise Conflict("this order already has a review") from exc

    def hide_review(self, review_id: UUID) -> dict | None:
        return self._one(
            f"UPDATE merchant_reviews SET hidden = true, updated_at = now() WHERE id = %s RETURNING {REVIEW_COLS}",
            (review_id,),
        )

    def ratings(self) -> dict[str, tuple[float | None, int]]:
        rows = self._all(
            "SELECT merchant_id, avg(rating) AS avg, count(*) AS n FROM merchant_reviews WHERE NOT hidden "
            "GROUP BY merchant_id"
        )
        return {r["merchant_id"]: (round(float(r["avg"]), 2), int(r["n"])) for r in rows}

    def visible_reviews(self, merchant_id: str, limit: int = 20) -> list[dict]:
        return self._all(
            "SELECT id, rating, comment, created_at FROM merchant_reviews WHERE merchant_id = %s AND NOT hidden "
            "ORDER BY created_at DESC, id DESC LIMIT %s",
            (merchant_id, limit),
        )

    def trust_stats(self) -> dict[str, dict[str, int]]:
        """Per merchant, from data the system already records (active schema):
        orders = orders placed with it; blocked_injections = policy decisions failing P8; fake_discounts = decisions
        failing P6 (claimed discount vs 30-day median); fake_stock = reserve_failed OUT_OF_STOCK (actor = merchant).
        The same audit signals research.trust_from_audit reads, counted over the whole schema
        (index audit_log_action_seq, schema step 130).
        """
        out: dict[str, dict[str, int]] = {}

        def bump(mid: str | None, key: str, n: int) -> None:
            if mid:
                out.setdefault(mid, {"orders": 0, "blocked_injections": 0, "fake_discounts": 0, "fake_stock": 0})
                out[mid][key] += int(n)

        for r in self._all("SELECT data ->> 'merchant_id' AS mid, count(*) AS n FROM orders GROUP BY 1"):
            bump(r["mid"], "orders", r["n"])
        rows = self._all(
            """
            SELECT CASE WHEN action = 'decision' THEN d ->> 'merchant' ELSE actor END AS mid,
                   count(*) FILTER (WHERE action = 'decision' AND d -> 'failed_rules' ? 'P8') AS p8,
                   count(*) FILTER (WHERE action = 'decision' AND d -> 'failed_rules' ? 'P6') AS p6,
                   count(*) FILTER (WHERE action = 'reserve_failed' AND d ->> 'error' = 'OUT_OF_STOCK') AS oos
            FROM (
                SELECT action, actor,
                       CASE WHEN left(detail, 1) = '{' THEN detail::jsonb ELSE '{}'::jsonb END AS d
                FROM audit_log WHERE action IN ('decision', 'reserve_failed')
            ) a
            GROUP BY 1
            """
        )
        for r in rows:
            bump(r["mid"], "blocked_injections", r["p8"])
            bump(r["mid"], "fake_discounts", r["p6"])
            bump(r["mid"], "fake_stock", r["oos"])
        return out
