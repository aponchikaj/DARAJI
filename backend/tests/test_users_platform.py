"""User platform (docs/plans/platform/production-plan.md): Supabase token auth, /api/me*, operator queues, public
shop pages, ownership isolation, DB guards, notifications on state changes, and the unchanged anonymous flow.

Tokens are signed with a local ES256 key; the app's verifier is swapped for that key (no network, no JWKS).
"""

from __future__ import annotations

import time
import uuid
from datetime import date, timedelta
from types import SimpleNamespace as NS

import httpx
import jwt
import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from daraji_backend.agent.shopper import Shopper
from daraji_backend.orchestrator.app import create_app
from daraji_backend.users import auth as auth_mod
from daraji_backend.users.models import contains_card_number
from daraji_backend.users.repo import UsersRepo, decode_cursor, encode_cursor

ISSUER = "http://supabase.test/auth/v1"
KEY = ec.generate_private_key(ec.SECP256R1())
OTHER_KEY = ec.generate_private_key(ec.SECP256R1())


def token(
    sub: uuid.UUID | str,
    *,
    exp_in: int = 3600,
    aud: str = "authenticated",
    iss: str = ISSUER,
    key=KEY,
    email: str | None = None,
    meta: dict | None = None,
    alg: str = "ES256",
    extra: dict | None = None,
) -> str:
    now = int(time.time())
    claims = {
        "sub": str(sub),
        "aud": aud,
        "iss": iss,
        "iat": now,
        "exp": now + exp_in,
        "role": "authenticated",
        "email": email if email is not None else f"{str(sub)[:8]}@example.com",
        "user_metadata": meta or {},
        **(extra or {}),
    }
    return jwt.encode(claims, key, algorithm=alg, headers={"kid": "test"})


def bearer(sub, **kw) -> dict:
    return {"Authorization": f"Bearer {token(sub, **kw)}"}


@pytest.fixture
async def api(h):
    h.orch_app.state.token_verifier = auth_mod.static_key_verifier(KEY.public_key(), ISSUER)
    return h


A = uuid.UUID("aaaaaaaa-0000-4000-8000-000000000001")
B = uuid.UUID("bbbbbbbb-0000-4000-8000-000000000002")


async def me(h, user) -> dict:
    r = await h.api.get("/api/me", headers=bearer(user))
    assert r.status_code == 200, r.text
    return r.json()


def sql(h, query: str, args=()):
    with h.service.db.lock:
        return h.service.db.conn.execute(query, args)


async def make_operator(h, user):
    await me(h, user)
    sql(h, "UPDATE profiles SET role = 'operator' WHERE user_id = %s", (user,))


async def owned_mandate(h, user, max_amount: float = 300) -> str:
    terms = {
        "max_amount": max_amount,
        "categories": ["headphones", "accessories"],
        "deadline": (date.today() + timedelta(days=5)).isoformat(),
    }
    r = await h.api.post("/api/mandates", json=terms, headers=bearer(user))
    assert r.status_code == 200, r.text
    mid = r.json()["mandate_id"]
    r = await h.api.post(f"/api/mandates/{mid}/confirm", json={})
    assert r.status_code == 200, r.text
    return mid


async def owned_held(h, user, product: str = "A-101"):
    await me(h, user)
    return await h.held(product, mandate_id=await owned_mandate(h, user))


async def owned_captured(h, user):
    order = await owned_held(h, user)
    assert (await h.api.post(f"/api/demo/orders/{order.order_id}/deliver", json={})).status_code == 200
    r = await h.api.post(f"/api/orders/{order.order_id}/confirm-ok")
    assert r.status_code == 200 and r.json()["state"] == "CAPTURED", r.text
    return order


# =========================================================================== auth


async def test_valid_token_creates_the_profile_once(api):
    h = api
    p = await me(h, A)
    assert p["user_id"] == str(A) and p["role"] == "user" and p["locale"] == "ka"
    assert set(p) == {
        "user_id",
        "email",
        "full_name",
        "phone",
        "locale",
        "role",
        "default_max_amount",
        "default_auto_approve_limit",
        "default_auto_refund_limit",
        "created_at",
    }
    await me(h, A)
    assert sql(h, "SELECT count(*) FROM profiles").fetchone()[0] == 1


async def test_claims_are_initial_values_only(api):
    h = api
    r = await h.api.get("/api/me", headers=bearer(A, meta={"full_name": "Nino", "locale": "en"}))
    assert r.json()["full_name"] == "Nino" and r.json()["locale"] == "en"
    await h.api.patch("/api/me", json={"full_name": "Nino B"}, headers=bearer(A))
    r = await h.api.get("/api/me", headers=bearer(A, meta={"full_name": "Other", "locale": "ka"}))
    assert r.json()["full_name"] == "Nino B" and r.json()["locale"] == "en"


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer"},
        {"Authorization": "Basic abc"},
        {"Authorization": "Bearer not-a-jwt"},
    ],
    ids=["missing", "empty", "basic", "garbage"],
)
async def test_missing_or_malformed_token_is_401(api, headers):
    r = await api.api.get("/api/me", headers=headers)
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "kw",
    [
        {"exp_in": -120},
        {"aud": "anon"},
        {"iss": "http://evil.test/auth/v1"},
        {"key": OTHER_KEY},
    ],
    ids=["expired", "wrong_aud", "wrong_iss", "bad_signature"],
)
async def test_invalid_token_is_401(api, kw):
    r = await api.api.get("/api/me", headers=bearer(A, **kw))
    assert r.status_code == 401
    assert api.service.db.conn.execute("SELECT count(*) FROM profiles").fetchone()[0] == 0


async def test_hs256_and_non_uuid_sub_are_refused(api):
    hs = jwt.encode(
        {"sub": str(A), "aud": "authenticated", "iss": ISSUER, "exp": int(time.time()) + 60}, "x" * 32, "HS256"
    )
    assert (await api.api.get("/api/me", headers={"Authorization": f"Bearer {hs}"})).status_code == 401
    assert (await api.api.get("/api/me", headers=bearer("not-a-uuid"))).status_code == 401


async def test_role_comes_from_the_database_not_the_token(api):
    h = api
    evil = bearer(A, meta={"role": "operator"}, extra={"app_metadata": {"role": "operator"}, "user_role": "operator"})
    assert (await h.api.get("/api/admin/users", headers=evil)).status_code == 403
    assert (await me(h, A))["role"] == "user"
    sql(h, "UPDATE profiles SET role = 'operator' WHERE user_id = %s", (A,))
    assert (await h.api.get("/api/admin/users", headers=bearer(A))).status_code == 200


async def test_admin_routes_need_a_token(api):
    assert (await api.api.get("/api/admin/users")).status_code == 401
    assert (await api.api.get("/api/admin/disputes")).status_code == 401


async def test_deleted_profile_is_refused(api):
    h = api
    await me(h, A)
    sql(h, "UPDATE profiles SET deleted_at = now() WHERE user_id = %s", (A,))
    assert (await h.api.get("/api/me", headers=bearer(A))).status_code == 403


def test_jwks_verifier_uses_the_supabase_urls():
    from daraji_backend.config import Settings

    s = Settings(_env_file=None, SUPABASE_URL="https://ref.supabase.co/")
    v = auth_mod.jwks_verifier(s)
    assert v.issuer == "https://ref.supabase.co/auth/v1" and v.audience == "authenticated"
    assert s.supabase_jwks_url == "https://ref.supabase.co/auth/v1/.well-known/jwks.json"


def test_jwks_fetch_failure_is_unavailable_not_invalid():
    def down(_t):
        raise jwt.PyJWKClientConnectionError("down")

    v = auth_mod.TokenVerifier(down, ISSUER, "authenticated")
    with pytest.raises(auth_mod.AuthUnavailable):
        v.verify(token(A))


# =========================================================================== account


async def test_patch_me_ignores_role_and_validates(api):
    h = api
    await me(h, A)
    r = await h.api.patch(
        "/api/me", json={"role": "operator", "phone": "+995 555 12 34 56", "default_max_amount": 400}, headers=bearer(A)
    )
    assert r.status_code == 200 and r.json()["role"] == "user" and r.json()["default_max_amount"] == 400
    assert (await h.api.patch("/api/me", json={"locale": "fr"}, headers=bearer(A))).status_code == 422
    assert (await h.api.patch("/api/me", json={"default_max_amount": -1}, headers=bearer(A))).status_code == 422


async def test_dashboard_counts_my_held_money(api):
    h = api
    order = await owned_held(h, A)
    d = (await h.api.get("/api/me/dashboard", headers=bearer(A))).json()
    assert d["held_amount"] == order.total and d["active_orders"] == 1 and d["orders_by_state"] == {"HELD": 1}
    assert d["unread_notifications"] >= 1 and d["open_disputes"] == 0 and d["spent_this_month"] == 0
    other = (await h.api.get("/api/me/dashboard", headers=bearer(B))).json()
    assert other["held_amount"] == 0 and other["orders_by_state"] == {}


async def test_spent_this_month_counts_captured(api):
    h = api
    order = await owned_captured(h, A)
    d = (await h.api.get("/api/me/dashboard", headers=bearer(A))).json()
    assert d["spent_this_month"] == order.total and d["held_amount"] == 0 and d["active_orders"] == 0


async def test_my_orders_and_mandates_are_mine_only(api):
    h = api
    order = await owned_held(h, A)
    await h.held("A-103")  # anonymous order on an anonymous mandate
    r = (await h.api.get("/api/me/orders", headers=bearer(A))).json()
    assert [o["order_id"] for o in r["items"]] == [order.order_id] and r["next_cursor"] is None
    assert "checkout_jwt" not in r["items"][0] and "receipts_count" in r["items"][0]  # the OrderView shape
    assert (await h.api.get("/api/me/orders?state=CAPTURED", headers=bearer(A))).json()["items"] == []
    assert (await h.api.get("/api/me/orders?state=NOPE", headers=bearer(A))).status_code == 422
    assert (await h.api.get("/api/me/orders", headers=bearer(B))).json()["items"] == []
    mandates = (await h.api.get("/api/me/mandates", headers=bearer(A))).json()["items"]
    assert [m["mandate_id"] for m in mandates] == [order.mandate_id]
    assert (await h.api.get("/api/me/mandates?status=closed", headers=bearer(A))).json()["items"] == []


async def test_new_order_inherits_the_mandate_owner(api):
    h = api
    order = await owned_held(h, A)
    assert sql(h, "SELECT user_id FROM orders WHERE order_id = %s", (order.order_id,)).fetchone()[0] == A


# =========================================================================== claim


def seed_session(h, session_id: str, mandate_ids: list[str]) -> None:
    turn_log = [
        {"turn": i + 1, "user": f"buy {i}", "reply": "ok", "events": [{"type": "mandate_draft", "mandate_id": m}]}
        for i, m in enumerate(mandate_ids)
    ]
    h.service.db.save_session(
        session_id, {"session_id": session_id, "mandate_id": mandate_ids[-1], "turn_log": turn_log}
    )


async def test_claim_links_only_unowned_rows_of_my_session(api):
    h = api
    m1, m2 = h.mandate(), h.mandate()
    order = await h.held("A-101", mandate_id=m1)
    seed_session(h, "web-1", [m1, m2])
    await me(h, B)
    sql(h, "UPDATE mandates SET user_id = %s WHERE mandate_id = %s", (B, m2))  # B owns m2 already
    r = await h.api.post("/api/me/claim", json={"session_id": "web-1"}, headers=bearer(A))
    assert r.status_code == 200 and r.json() == {"mandates": 1, "orders": 1, "chats": 1}
    assert sql(h, "SELECT user_id FROM mandates WHERE mandate_id = %s", (m2,)).fetchone()[0] == B
    assert sql(h, "SELECT user_id FROM orders WHERE order_id = %s", (order.order_id,)).fetchone()[0] == A
    # again, or by someone else: nothing left to claim, nothing stolen
    assert (await h.api.post("/api/me/claim", json={"session_id": "web-1"}, headers=bearer(A))).json() == {
        "mandates": 0,
        "orders": 0,
        "chats": 0,
    }
    assert (await h.api.post("/api/me/claim", json={"session_id": "web-1"}, headers=bearer(B))).json() == {
        "mandates": 0,
        "orders": 0,
        "chats": 0,
    }
    convs = (await h.api.get("/api/me/conversations", headers=bearer(A))).json()["items"]
    assert convs[0]["session_id"] == "web-1" and convs[0]["title"] == "buy 0" and convs[0]["message_count"] == 4
    assert (await h.api.get("/api/me/conversations", headers=bearer(B))).json()["items"] == []


async def test_claim_unknown_session_and_bad_id(api):
    h = api
    r = await h.api.post("/api/me/claim", json={"session_id": "never"}, headers=bearer(A))
    assert r.json() == {"mandates": 0, "orders": 0, "chats": 0}
    assert (await h.api.post("/api/me/claim", json={"session_id": "bad id!"}, headers=bearer(A))).status_code == 422
    assert (await h.api.post("/api/me/claim", json={"session_id": "x"})).status_code == 401


async def test_shared_demo_session_can_never_be_claimed(api):
    # "demo" is the default session every anonymous visitor shares: claiming it would take their orders
    h = api
    m = h.mandate()
    await h.held("A-101", mandate_id=m)
    seed_session(h, "demo", [m])
    r = await h.api.post("/api/me/claim", json={"session_id": "demo"}, headers=bearer(A))
    assert r.status_code == 200 and r.json() == {"mandates": 0, "orders": 0, "chats": 0}
    assert sql(h, "SELECT user_id FROM mandates WHERE mandate_id = %s", (m,)).fetchone()[0] is None


# =========================================================================== anonymous flow unchanged


async def test_anonymous_mandate_unchanged_and_bad_token_is_anonymous(api):
    h = api
    terms = {"max_amount": 200, "deadline": (date.today() + timedelta(days=3)).isoformat()}
    plain = await h.api.post("/api/mandates", json=terms)
    bad = await h.api.post("/api/mandates", json=terms, headers={"Authorization": "Bearer junk"})
    expired = await h.api.post("/api/mandates", json=terms, headers=bearer(A, exp_in=-100))
    for r in (plain, bad, expired):
        assert r.status_code == 200
    assert set(plain.json()) == set(bad.json()) == set(expired.json())
    ids = [r.json()["mandate_id"] for r in (plain, bad, expired)]
    owners = sql(h, "SELECT user_id FROM mandates WHERE mandate_id = ANY(%s)", (ids,)).fetchall()
    assert owners == [(None,)] * 3
    assert sql(h, "SELECT count(*) FROM profiles").fetchone()[0] == 0


class TalkLLM:
    provider, model = "gemini", "m"

    async def chat(self, *, system, messages, tools):
        return NS(content=[NS(type="text", text="პასუხი")], stop_reason="end_turn")


async def test_anonymous_chat_unchanged_and_signed_in_chat_is_linked(api):
    h = api
    app = create_app(h.service, Shopper(h.service, TalkLLM()), run_background=False)
    app.state.token_verifier = auth_mod.static_key_verifier(KEY.public_key(), ISSUER)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        plain = await c.post("/api/chat", json={"session_id": "anon", "message": "hi"})
        bad = await c.post("/api/chat", json={"session_id": "anon2", "message": "hi"}, headers={"Authorization": "x"})
        mine = await c.post("/api/chat", json={"session_id": "mine", "message": "hi"}, headers=bearer(A))
    assert plain.status_code == bad.status_code == mine.status_code == 200
    assert plain.json()["reply"] == bad.json()["reply"] == mine.json()["reply"] == "პასუხი"
    assert set(plain.json()) == set(mine.json())
    rows = dict(sql(h, "SELECT session_id, user_id FROM chat_sessions").fetchall())
    assert rows == {"anon": None, "anon2": None, "mine": A}


async def test_anonymous_order_gets_no_notification(api):
    h = api
    await h.held()
    assert sql(h, "SELECT count(*) FROM notifications").fetchone()[0] == 0


# =========================================================================== notifications on state change


async def test_state_changes_notify_the_owner(api):
    h = api
    order = await owned_captured(h, A)
    items = (await h.api.get("/api/me/notifications", headers=bearer(A))).json()["items"]
    kinds = [n["kind"] for n in items]
    assert kinds == ["order_update", "order_update"]  # newest first: CAPTURED, HELD
    assert all(n["order_id"] == order.order_id and n["link"] == f"/orders/{order.order_id}" for n in items)
    assert items[0]["title"] == "გადახდა დასრულდა"
    assert (await h.api.get("/api/me/notifications", headers=bearer(B))).json()["items"] == []


async def test_approval_needed_and_english(api):
    h = api
    await h.api.get("/api/me", headers=bearer(A, meta={"locale": "en"}))
    mid = await owned_mandate(h, A)
    order = await h.buy("A-102", mandate_id=mid)  # 249 GEL > auto_approve_limit 150: P9
    assert order.state.value == "APPROVAL_PENDING"
    items = (await h.api.get("/api/me/notifications", headers=bearer(A))).json()["items"]
    assert items[0]["kind"] == "approval_needed" and items[0]["title"] == "Your order needs your approval"


async def test_notification_failure_never_breaks_the_state_change(api, monkeypatch):
    h = api

    def boom(*_a, **_k):
        raise psycopg.OperationalError("db hiccup")

    monkeypatch.setattr(UsersRepo, "notify_order_owner", boom)
    order = await owned_held(h, A)
    assert order.state.value == "HELD"
    actions = [e["action"] for e in h.service.audit.entries(order.order_id)]
    assert "notify_failed" in actions and actions.count("state") >= 3


async def test_disabled_kind_is_not_delivered(api):
    h = api
    await me(h, A)
    r = await h.api.put(
        "/api/me/notification-settings",
        json={"items": [{"kind": "order_update", "channel": "in_app", "enabled": False}]},
        headers=bearer(A),
    )
    assert r.status_code == 200
    assert {"kind": "order_update", "channel": "in_app", "enabled": False} in r.json()["items"]
    assert len(r.json()["items"]) == 14
    await owned_held(h, A)
    assert (await h.api.get("/api/me/notifications", headers=bearer(A))).json()["items"] == []


async def test_read_one_read_all_and_isolation(api):
    h = api
    await owned_captured(h, A)
    items = (await h.api.get("/api/me/notifications", headers=bearer(A))).json()["items"]
    nid = items[0]["id"]
    assert (await h.api.post(f"/api/me/notifications/{nid}/read", headers=bearer(B))).status_code == 404
    r = await h.api.post(f"/api/me/notifications/{nid}/read", headers=bearer(A))
    assert r.status_code == 200 and r.json()["read_at"]
    unread = (await h.api.get("/api/me/notifications?unread=true", headers=bearer(A))).json()["items"]
    assert [n["id"] for n in unread] == [items[1]["id"]]
    assert (await h.api.post("/api/me/notifications/read-all", headers=bearer(A))).json() == {"updated": 1}
    assert (await h.api.get("/api/me/notifications?unread=true", headers=bearer(A))).json()["items"] == []


async def test_notification_settings_defaults(api):
    r = (await api.api.get("/api/me/notification-settings", headers=bearer(A))).json()["items"]
    assert {"kind": "approval_needed", "channel": "in_app", "enabled": True} in r
    assert {"kind": "approval_needed", "channel": "email", "enabled": False} in r
    bad = {"items": [{"kind": "spam", "channel": "in_app", "enabled": True}]}
    assert (await api.api.put("/api/me/notification-settings", json=bad, headers=bearer(A))).status_code == 422


# =========================================================================== addresses + pagination


ADDR = {"recipient": "Nino", "city": "თბილისი", "line1": "რუსთაველის 1"}


async def test_addresses_crud_default_and_isolation(api):
    h = api
    first = (await h.api.post("/api/me/addresses", json=ADDR, headers=bearer(A))).json()
    second = (await h.api.post("/api/me/addresses", json={**ADDR, "label": "Work"}, headers=bearer(A))).json()
    assert first["is_default"] is True and second["is_default"] is False  # the first one becomes default
    third = await h.api.post("/api/me/addresses", json={**ADDR, "is_default": True}, headers=bearer(A))
    assert third.status_code == 201 and third.json()["is_default"]
    defaults = sql(h, "SELECT count(*) FROM addresses WHERE user_id = %s AND is_default", (A,)).fetchone()[0]
    assert defaults == 1
    sid = second["id"]
    for method, path, body in (
        ("PATCH", f"/api/me/addresses/{sid}", {"city": "ბათუმი"}),
        ("DELETE", f"/api/me/addresses/{sid}", None),
        ("POST", f"/api/me/addresses/{sid}/default", None),
    ):
        r = await h.api.request(method, path, json=body, headers=bearer(B))
        assert r.status_code == 404, (method, path)
    r = await h.api.post(f"/api/me/addresses/{sid}/default", headers=bearer(A))
    assert r.json()["is_default"] is True
    assert sql(h, "SELECT count(*) FROM addresses WHERE is_default").fetchone()[0] == 1
    r = await h.api.patch(f"/api/me/addresses/{sid}", json={"city": "ბათუმი", "recipient": None}, headers=bearer(A))
    assert r.status_code == 422
    r = await h.api.patch(f"/api/me/addresses/{sid}", json={"city": "ბათუმი"}, headers=bearer(A))
    assert r.json()["city"] == "ბათუმი" and r.json()["label"] == "Work"
    assert (await h.api.delete(f"/api/me/addresses/{sid}", headers=bearer(A))).status_code == 204
    assert (await h.api.delete(f"/api/me/addresses/{sid}", headers=bearer(A))).status_code == 404
    assert (await h.api.get("/api/me/addresses", headers=bearer(B))).json()["items"] == []


async def test_cursor_pagination_walks_every_row_once(api):
    h = api
    for i in range(5):
        r = await h.api.post("/api/me/addresses", json={**ADDR, "label": f"L{i}"}, headers=bearer(A))
        assert r.status_code == 201
    seen, cursor, pages = [], None, 0
    while True:
        q = "/api/me/addresses?limit=2" + (f"&cursor={cursor}" if cursor else "")
        body = (await h.api.get(q, headers=bearer(A))).json()
        seen += [a["label"] for a in body["items"]]
        pages += 1
        cursor = body["next_cursor"]
        if not cursor:
            break
    assert pages == 3 and seen == ["L4", "L3", "L2", "L1", "L0"]
    assert (await h.api.get("/api/me/addresses?limit=101", headers=bearer(A))).status_code == 422
    assert (await h.api.get("/api/me/addresses?cursor=%%%", headers=bearer(A))).status_code == 422


def test_cursor_roundtrip_and_garbage():
    from datetime import UTC, datetime

    ts = datetime(2026, 12, 6, 12, tzinfo=UTC)
    assert decode_cursor(encode_cursor(ts, "ORD-1")) == (ts, "ORD-1")
    with pytest.raises(ValueError):
        decode_cursor("bm90LWpzb24")


async def test_db_allows_one_default_address_per_user(api):
    h = api
    await me(h, A)
    ins = "INSERT INTO addresses (user_id, recipient, city, line1, is_default) VALUES (%s, 'n', 'c', 'l', true)"
    sql(h, ins, (A,))
    with pytest.raises(psycopg.errors.UniqueViolation):
        sql(h, ins, (A,))


# =========================================================================== payment methods


CARD = {"brand": "visa", "last4": "4242", "exp_month": 12, "exp_year": 2030}


@pytest.mark.parametrize(
    "body",
    [
        {**CARD, "number": "4111111111111111"},
        {**CARD, "number": "4111 1111 1111 1111"},
        {**CARD, "pan": "4111-1111-1111-1"},  # 13 digits
        {**CARD, "brand": "4111111111111111111"},  # 19 digits
        {**CARD, "nested": {"x": ["5500005555555559"]}},
        {**CARD, "raw": 4111111111111111},
    ],
)
async def test_full_card_number_is_refused_by_the_api(api, body):
    r = await api.api.post("/api/me/payment-methods", json=body, headers=bearer(A))
    assert r.status_code == 422
    assert api.service.db.conn.execute("SELECT count(*) FROM payment_methods").fetchone()[0] == 0


def test_card_number_detector_bounds():
    assert contains_card_number("4111111111111") and contains_card_number("x 4111 1111 1111 1111 y")
    assert not contains_card_number("411111111111")  # 12 digits
    assert not contains_card_number({"last4": "4242", "exp_year": 2030, "flag": True})


@pytest.mark.parametrize(
    "brand, last4, token_ref",
    [
        ("4111111111111111", "4242", None),
        ("visa", "42a2", None),
        ("visa", "4242", "tok_4111111111111111"),
        ("visa", "4242", "4111-1111-1111-1111"),
    ],
)
async def test_full_card_number_is_refused_by_the_db_check(api, brand, last4, token_ref):
    h = api
    await me(h, A)
    with pytest.raises(psycopg.errors.CheckViolation):
        sql(
            h,
            "INSERT INTO payment_methods (user_id, brand, last4, exp_month, exp_year, token_ref) "
            "VALUES (%s, %s, %s, 1, 2030, %s)",
            (A, brand, last4, token_ref),
        )


async def test_payment_methods_crud_default_isolation(api):
    h = api
    one = (await h.api.post("/api/me/payment-methods", json=CARD, headers=bearer(A))).json()
    two = (await h.api.post("/api/me/payment-methods", json={**CARD, "last4": "0005"}, headers=bearer(A))).json()
    assert one["is_default"] and not two["is_default"] and one["provider"] == "tbc" and "token_ref" not in one
    assert (await h.api.post(f"/api/me/payment-methods/{two['id']}/default", headers=bearer(B))).status_code == 404
    assert (await h.api.delete(f"/api/me/payment-methods/{two['id']}", headers=bearer(B))).status_code == 404
    r = await h.api.post(f"/api/me/payment-methods/{two['id']}/default", headers=bearer(A))
    assert r.json()["is_default"]
    items = (await h.api.get("/api/me/payment-methods", headers=bearer(A))).json()["items"]
    assert sorted((p["last4"], p["is_default"]) for p in items) == [("0005", True), ("4242", False)]
    assert (await h.api.delete(f"/api/me/payment-methods/{one['id']}", headers=bearer(A))).status_code == 204
    assert (await h.api.get("/api/me/payment-methods", headers=bearer(B))).json()["items"] == []
    with pytest.raises(psycopg.errors.UniqueViolation):
        sql(h, "UPDATE payment_methods SET is_default = true WHERE user_id = %s", (A,))  # only one left: add one
        sql(
            h,
            "INSERT INTO payment_methods (user_id, brand, last4, exp_month, exp_year, is_default) "
            "VALUES (%s, 'visa', '1111', 1, 2030, true)",
            (A,),
        )


# =========================================================================== watchlist


async def test_watchlist_fills_title_and_price_from_the_catalog(api):
    h = api
    r = await h.api.post(
        "/api/me/watchlist",
        json={"merchant_id": "merchant_a", "product_id": "A-101", "target_price": 99},
        headers=bearer(A),
    )
    assert r.status_code == 201, r.text
    w = r.json()
    assert w["title"] == "უსადენო ყურსასმენი Sonic S1" and w["last_price"] == 129.0 and w["target_price"] == 99
    dup = await h.api.post(
        "/api/me/watchlist", json={"merchant_id": "merchant_a", "product_id": "A-101"}, headers=bearer(A)
    )
    assert dup.status_code == 409
    nope = await h.api.post(
        "/api/me/watchlist", json={"merchant_id": "merchant_z", "product_id": "A-1"}, headers=bearer(A)
    )
    assert nope.status_code == 404
    gone = await h.api.post(
        "/api/me/watchlist", json={"merchant_id": "merchant_a", "product_id": "X-9"}, headers=bearer(A)
    )
    assert gone.status_code == 404
    assert (
        await h.api.patch(f"/api/me/watchlist/{w['id']}", json={"target_price": 80}, headers=bearer(B))
    ).status_code == 404
    r = await h.api.patch(f"/api/me/watchlist/{w['id']}", json={"target_price": 80}, headers=bearer(A))
    assert r.json()["target_price"] == 80
    assert (await h.api.delete(f"/api/me/watchlist/{w['id']}", headers=bearer(B))).status_code == 404
    assert (await h.api.delete(f"/api/me/watchlist/{w['id']}", headers=bearer(A))).status_code == 204
    assert (await h.api.get("/api/me/watchlist", headers=bearer(A))).json()["items"] == []


# =========================================================================== disputes


async def test_dispute_open_cancel_reopen_and_audit(api):
    h = api
    order = await owned_held(h, A)
    body = {"order_id": order.order_id, "reason": "damaged", "description": "ყუთი დაზიანებულია"}
    r = await h.api.post("/api/me/disputes", json=body, headers=bearer(A))
    assert r.status_code == 201 and r.json()["status"] == "open"
    did = r.json()["id"]
    assert (await h.api.post("/api/me/disputes", json=body, headers=bearer(A))).status_code == 409  # one open
    entry = [e for e in h.service.audit.entries(order.order_id) if e["action"] == "dispute_opened"]
    assert entry and entry[0]["actor"] == "human" and entry[0]["detail"] == {"dispute_id": did, "reason": "damaged"}
    assert (await h.api.get(f"/api/me/disputes/{did}", headers=bearer(B))).status_code == 404
    assert (await h.api.post(f"/api/me/disputes/{did}/cancel", headers=bearer(B))).status_code == 404
    r = await h.api.post(f"/api/me/disputes/{did}/cancel", headers=bearer(A))
    assert r.json()["status"] == "cancelled"
    assert (await h.api.post(f"/api/me/disputes/{did}/cancel", headers=bearer(A))).status_code == 409
    assert (await h.api.post("/api/me/disputes", json=body, headers=bearer(A))).status_code == 201
    assert len((await h.api.get("/api/me/disputes", headers=bearer(A))).json()["items"]) == 2
    assert h.service.db.get_order(order.order_id).state.value == "HELD"  # bookkeeping only: no money moved


async def test_dispute_only_on_my_order_in_allowed_states(api):
    h = api
    order = await owned_held(h, A)
    body = {"order_id": order.order_id, "reason": "other"}
    assert (await h.api.post("/api/me/disputes", json=body, headers=bearer(B))).status_code == 404
    denied = await h.buy("A-101", mandate_id=await owned_mandate(h, A, max_amount=10))
    assert denied.state.value == "DENIED"
    r = await h.api.post("/api/me/disputes", json={"order_id": denied.order_id, "reason": "other"}, headers=bearer(A))
    assert r.status_code == 409
    bad = await h.api.post("/api/me/disputes", json={**body, "reason": "angry"}, headers=bearer(A))
    assert bad.status_code == 422


async def test_db_allows_one_open_dispute_per_order(api):
    h = api
    order = await owned_held(h, A)
    ins = "INSERT INTO disputes (order_id, user_id, reason) VALUES (%s, %s, 'other')"
    sql(h, ins, (order.order_id, A))
    with pytest.raises(psycopg.errors.UniqueViolation):
        sql(h, ins, (order.order_id, A))


# =========================================================================== support


async def test_tickets_thread_close_and_isolation(api):
    h = api
    r = await h.api.post(
        "/api/me/tickets",
        json={"subject": "Help", "category": "payment", "body": "where is my money"},
        headers=bearer(A),
    )
    assert r.status_code == 201 and r.json()["status"] == "open"
    tid = r.json()["id"]
    assert (await h.api.get(f"/api/me/tickets/{tid}", headers=bearer(B))).status_code == 404
    assert (
        await h.api.post(f"/api/me/tickets/{tid}/messages", json={"body": "x"}, headers=bearer(B))
    ).status_code == 404
    assert (await h.api.post(f"/api/me/tickets/{tid}/close", headers=bearer(B))).status_code == 404
    r = await h.api.post(f"/api/me/tickets/{tid}/messages", json={"body": "any news?"}, headers=bearer(A))
    assert r.status_code == 201 and r.json()["author_role"] == "user"
    detail = (await h.api.get(f"/api/me/tickets/{tid}", headers=bearer(A))).json()
    assert [m["body"] for m in detail["messages"]] == ["where is my money", "any news?"]
    assert detail["status"] == "waiting_support"
    assert (await h.api.post(f"/api/me/tickets/{tid}/close", headers=bearer(A))).json()["status"] == "closed"
    assert (
        await h.api.post(f"/api/me/tickets/{tid}/messages", json={"body": "?"}, headers=bearer(A))
    ).status_code == 409
    assert (await h.api.get("/api/me/tickets", headers=bearer(B))).json()["items"] == []


async def test_ticket_order_must_be_mine(api):
    h = api
    order = await owned_held(h, A)
    body = {"subject": "s", "body": "b", "order_id": order.order_id}
    assert (await h.api.post("/api/me/tickets", json=body, headers=bearer(B))).status_code == 404
    assert (await h.api.post("/api/me/tickets", json=body, headers=bearer(A))).status_code == 201


async def test_contact_form_creates_a_ticket_and_is_rate_limited(api):
    h = api
    body = {"email": "a@b.ge", "subject": "Hi", "body": "question"}
    first = await h.api.post("/api/contact", json=body)
    assert first.status_code == 201 and first.json()["status"] == "open"
    signed = await h.api.post("/api/contact", json=body, headers=bearer(A))
    owner = sql(h, "SELECT user_id FROM support_tickets WHERE id = %s", (signed.json()["id"],)).fetchone()[0]
    assert owner == A
    assert (await h.api.post("/api/contact", json={**body, "email": "nope"})).status_code == 422
    codes = [(await h.api.post("/api/contact", json=body)).status_code for _ in range(5)]
    assert codes[-1] == 429 and codes.count(201) == 3  # CONTACT_RATE_PER_IP = 5 per hour


# =========================================================================== reviews and merchants


async def test_review_only_for_my_captured_order_once(api):
    h = api
    held = await owned_held(h, A, "A-103")
    r = await h.api.post("/api/me/reviews", json={"order_id": held.order_id, "rating": 5}, headers=bearer(A))
    assert r.status_code == 409
    order = await owned_captured(h, A)
    body = {"order_id": order.order_id, "rating": 4, "comment": "კარგი"}
    assert (await h.api.post("/api/me/reviews", json=body, headers=bearer(B))).status_code == 404
    r = await h.api.post("/api/me/reviews", json=body, headers=bearer(A))
    assert r.status_code == 201 and r.json()["merchant_id"] == "merchant_a"
    assert (await h.api.post("/api/me/reviews", json=body, headers=bearer(A))).status_code == 409
    assert (await h.api.post("/api/me/reviews", json={**body, "rating": 6}, headers=bearer(A))).status_code == 422
    shop = (await h.api.get("/api/merchants/merchant_a")).json()
    assert shop["rating_avg"] == 4 and shop["rating_count"] == 1
    assert shop["reviews"][0]["comment"] == "კარგი" and "user_id" not in shop["reviews"][0]
    await make_operator(h, B)
    rid = r.json()["id"]
    assert (await h.api.post(f"/api/admin/reviews/{rid}/hide", headers=bearer(A))).status_code == 403
    assert (await h.api.post(f"/api/admin/reviews/{rid}/hide", headers=bearer(B))).json()["hidden"] is True
    shop = (await h.api.get("/api/merchants/merchant_a")).json()
    assert shop["rating_count"] == 0 and shop["reviews"] == []


async def test_merchant_directory_trust_from_existing_data(api):
    h = api
    await h.held()  # one order at merchant_a
    h.service.audit.append("ORD-X", "policy", "decision", {"failed_rules": ["P8", "P6"], "merchant": "merchant_b"})
    h.service.audit.append(None, "merchant_b", "reserve_failed", {"error": "OUT_OF_STOCK"})
    r = await h.api.get("/api/merchants")
    assert r.status_code == 200
    shops = {m["merchant_id"]: m for m in r.json()}
    assert set(shops) == {"merchant_a", "merchant_b", "merchant_c"}
    assert shops["merchant_a"]["trust"]["orders"] == 1 and shops["merchant_a"]["local"] is True
    assert shops["merchant_a"]["name"] == "მაღაზია A"
    assert shops["merchant_b"]["trust"] == {"orders": 0, "blocked_injections": 1, "fake_discounts": 1, "fake_stock": 1}
    assert shops["merchant_c"]["rating_avg"] is None and shops["merchant_c"]["rating_count"] == 0
    assert (await h.api.get("/api/merchants/merchant_z")).status_code == 404


# =========================================================================== privacy


async def test_export_has_my_rows_only_and_is_recorded(api):
    h = api
    order = await owned_held(h, A)
    await h.api.post("/api/me/addresses", json=ADDR, headers=bearer(A))
    await h.api.post("/api/me/addresses", json=ADDR, headers=bearer(B))
    r = await h.api.get("/api/me/export", headers=bearer(A))
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    data = r.json()
    assert data["profile"]["user_id"] == str(A) and len(data["addresses"]) == 1
    assert [o["order_id"] for o in data["orders"]] == [order.order_id] and "checkout_jwt" not in data["orders"][0]
    assert [d["kind"] for d in data["data_requests"]] == ["export"]


async def test_delete_request_refused_while_money_is_held(api):
    h = api
    await owned_held(h, A)
    assert (await h.api.post("/api/me/delete", headers=bearer(A))).status_code == 409
    first = await h.api.post("/api/me/delete", headers=bearer(B))
    again = await h.api.post("/api/me/delete", headers=bearer(B))
    assert first.status_code == again.status_code == 202
    assert first.json()["id"] == again.json()["id"] and first.json()["status"] == "pending"


async def test_consents(api):
    h = api
    r = await h.api.put(
        "/api/me/consents", json={"kind": "terms", "version": "2026-12", "granted": True}, headers=bearer(A)
    )
    assert r.status_code == 200 and r.json()["granted"] is True
    await h.api.put(
        "/api/me/consents", json={"kind": "terms", "version": "2026-12", "granted": False}, headers=bearer(A)
    )
    items = (await h.api.get("/api/me/consents", headers=bearer(A))).json()["items"]
    assert [(c["kind"], c["granted"]) for c in items] == [("terms", False)]
    assert (await h.api.get("/api/me/consents", headers=bearer(B))).json()["items"] == []


# =========================================================================== operator


async def test_operator_users_and_roles(api):
    h = api
    await make_operator(h, A)
    await me(h, B)
    assert (await h.api.get("/api/admin/users", headers=bearer(B))).status_code == 403
    users = (await h.api.get("/api/admin/users?q=bbbbbbbb", headers=bearer(A))).json()["items"]
    assert [u["user_id"] for u in users] == [str(B)]
    r = await h.api.post(f"/api/admin/users/{B}/role", json={"role": "operator"}, headers=bearer(A))
    assert r.status_code == 200 and r.json()["role"] == "operator"
    assert (await h.api.get("/api/admin/users", headers=bearer(B))).status_code == 200
    assert (await h.api.post(f"/api/admin/users/{A}/role", json={"role": "user"}, headers=bearer(A))).status_code == 409
    missing = uuid.uuid4()
    assert (
        await h.api.post(f"/api/admin/users/{missing}/role", json={"role": "user"}, headers=bearer(A))
    ).status_code == 404
    assert [e for e in h.service.audit.entries() if e["action"] == "role_changed"]


async def test_operator_dispute_queue_is_bookkeeping_and_notifies(api):
    h = api
    order = await owned_held(h, A)
    did = (
        await h.api.post("/api/me/disputes", json={"order_id": order.order_id, "reason": "damaged"}, headers=bearer(A))
    ).json()["id"]
    await make_operator(h, B)
    queue = (await h.api.get("/api/admin/disputes?status=open", headers=bearer(B))).json()["items"]
    assert [d["id"] for d in queue] == [did] and queue[0]["user_email"]
    assert (
        await h.api.post(f"/api/admin/disputes/{did}/status", json={"status": "rejected"}, headers=bearer(A))
    ).status_code == 403
    r = await h.api.post(
        f"/api/admin/disputes/{did}/status", json={"status": "resolved_refund", "note": "ok"}, headers=bearer(B)
    )
    assert r.status_code == 200 and r.json()["status"] == "resolved_refund" and r.json()["resolved_at"]
    assert r.json()["resolved_by"] == str(B) and r.json()["resolution_note"] == "ok"
    again = await h.api.post(f"/api/admin/disputes/{did}/status", json={"status": "rejected"}, headers=bearer(B))
    assert again.status_code == 409
    assert h.service.db.get_order(order.order_id).state.value == "HELD"  # still on the human console
    kinds = [n["kind"] for n in (await h.api.get("/api/me/notifications", headers=bearer(A))).json()["items"]]
    assert "dispute_update" in kinds
    bogus = await h.api.post(f"/api/admin/disputes/{did}/status", json={"status": "cancelled"}, headers=bearer(B))
    assert bogus.status_code == 422


async def test_operator_ticket_reply_notifies_the_user(api):
    h = api
    tid = (await h.api.post("/api/me/tickets", json={"subject": "Q", "body": "b"}, headers=bearer(A))).json()["id"]
    await make_operator(h, B)
    assert [
        t["id"] for t in (await h.api.get("/api/admin/tickets?status=open", headers=bearer(B))).json()["items"]
    ] == [tid]
    r = await h.api.post(f"/api/admin/tickets/{tid}/messages", json={"body": "answer"}, headers=bearer(B))
    assert r.status_code == 201 and r.json()["author_role"] == "operator"
    assert (await h.api.get(f"/api/me/tickets/{tid}", headers=bearer(A))).json()["status"] == "waiting_user"
    notes = (await h.api.get("/api/me/notifications", headers=bearer(A))).json()["items"]
    assert notes[0]["kind"] == "support_reply" and notes[0]["link"] == f"/support/{tid}"
    r = await h.api.post(f"/api/admin/tickets/{tid}/status", json={"status": "closed"}, headers=bearer(B))
    assert r.json()["status"] == "closed"
    assert (await h.api.get(f"/api/admin/tickets/{tid}", headers=bearer(B))).json()["messages"][-1]["body"] == "answer"
