"""Production hardening of the user platform and hot paths (regression tests, one per fixed issue).

Reuses the token helpers of test_users_platform (local ES256 key, no network except a local JWKS server).
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from daraji_backend.users import auth as auth_mod
from daraji_backend.users.repo import UsersRepo
from tests.test_users_platform import ISSUER, KEY, token

C = uuid.UUID("cccccccc-0000-4000-8000-000000000003")


# =========================================================================== JWKS outage


class _Jwks:
    """A local JWKS endpoint that can be switched off (connection refused) and counts its hits."""

    def __init__(self):
        jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(KEY.public_key()))
        self.body = json.dumps({"keys": [jwk | {"kid": "test", "use": "sig", "alg": "ES256"}]}).encode()
        outer = self
        self.hits = 0

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                outer.hits += 1
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(outer.body)

            def log_message(self, *_a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/auth/v1/.well-known/jwks.json"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def jwks():
    srv = _Jwks()
    yield srv
    srv.stop()


def test_known_keys_keep_working_while_the_jwks_endpoint_is_down(jwks):
    """The key set expired from the cache and Supabase is unreachable: tokens signed with a key we already
    fetched must still verify (stale keys), instead of every signed-in request answering 503."""
    client = auth_mod._make_jwks_client(jwks.url, lifespan=0.05)
    verifier = auth_mod.TokenVerifier(
        lambda t: client.get_signing_key_from_jwt(t).key, issuer=ISSUER, audience="authenticated"
    )
    good = token(uuid.uuid4())
    assert verifier.verify(good)["aud"] == "authenticated"
    jwks.stop()
    time.sleep(0.1)  # cache expired
    assert verifier.verify(good)["aud"] == "authenticated"


def test_a_key_removed_from_the_jwks_stops_verifying(jwks):
    """Supabase revoked the signing key (it left the JWKS): after the cache lifespan, tokens it signed are
    refused. A per-kid key cache without expiry (cache_keys=True) kept trusting it until a restart."""
    client = auth_mod._make_jwks_client(jwks.url, lifespan=0.05)
    verifier = auth_mod.TokenVerifier(
        lambda t: client.get_signing_key_from_jwt(t).key, issuer=ISSUER, audience="authenticated"
    )
    old = token(uuid.uuid4())
    verifier.verify(old)
    other = ec.generate_private_key(ec.SECP256R1())
    jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(other.public_key()))
    jwks.body = json.dumps({"keys": [jwk | {"kid": "new", "use": "sig", "alg": "ES256"}]}).encode()
    time.sleep(0.1)
    with pytest.raises(auth_mod.InvalidToken):
        verifier.verify(old)


def test_jwks_outage_backs_off_instead_of_fetching_per_request(jwks):
    """While the endpoint is down, one failed fetch starts a back-off: later tokens (also unknown-kid ones)
    do not each wait for another connection attempt."""
    client = auth_mod._make_jwks_client(jwks.url, lifespan=0.05)
    verifier = auth_mod.TokenVerifier(
        lambda t: client.get_signing_key_from_jwt(t).key, issuer=ISSUER, audience="authenticated"
    )
    verifier.verify(token(uuid.uuid4()))
    jwks.stop()
    time.sleep(0.1)
    before = client.network_fetches
    t0 = time.monotonic()
    for _ in range(5):
        verifier.verify(token(uuid.uuid4()))
    with pytest.raises(auth_mod.InvalidToken):  # a kid we never saw: no forced refresh during the back-off
        verifier.verify(_rotated_kid_token())
    assert client.network_fetches - before <= 1
    assert time.monotonic() - t0 < 2


def _rotated_kid_token() -> str:
    now = int(time.time())
    claims = {"sub": str(C), "aud": "authenticated", "iss": ISSUER, "iat": now, "exp": now + 60}
    return jwt.encode(claims, KEY, algorithm="ES256", headers={"kid": "rotated"})


# =========================================================================== merchant MCP call deadline


async def test_a_merchant_that_never_answers_cannot_hold_the_caller_forever():
    """McpMerchantClient.call had no overall deadline: a shop that accepts the connection and never answers held
    the caller (often under the service lock: purchase, tick) for the MCP read timeouts (30 s per request,
    300 s for a stream). Now one deadline covers the whole call and the answer is MERCHANT_UNAVAILABLE."""
    import asyncio
    from contextlib import asynccontextmanager

    from daraji_backend.orchestrator.merchant_client import McpMerchantClient

    class Hung:
        async def initialize(self):
            return None

        async def call_tool(self, *_a, **_k):
            await asyncio.sleep(3600)

    @asynccontextmanager
    async def factory():
        yield Hung()

    client = McpMerchantClient("http://shop", "merchant_x", pin=None, mode="off", session_factory=factory)
    client.call_timeout_s = 0.2
    t0 = time.monotonic()
    res = await asyncio.wait_for(client.call("get_product", {"product_id": "A-101"}), 5)
    assert res["ok"] is False and res["error"].startswith("MERCHANT_UNAVAILABLE")
    assert time.monotonic() - t0 < 2


# =========================================================================== public trust stats


async def test_public_directory_does_not_rescan_orders_and_audit_per_request(h, monkeypatch):
    """GET /api/merchants is public: trust stats (full scans of orders and audit_log) are computed at most once
    per TRUST_CACHE_S, not per request. A demo reset (new schema) is never served the old schema's numbers."""
    calls = 0
    real = UsersRepo.trust_stats

    def counting(self):
        nonlocal calls
        calls += 1
        return real(self)

    monkeypatch.setattr(UsersRepo, "trust_stats", counting)
    for _ in range(3):
        assert (await h.api.get("/api/merchants")).status_code == 200
    assert (await h.api.get("/api/merchants/merchant_a")).status_code == 200
    assert calls == 1
    h.service.db.schema = h.service.db.schema + "_other"  # what demo reset changes (no real switch needed here)
    try:
        await h.api.get("/api/merchants")
    finally:
        h.service.db.schema = h.service.db.schema.removesuffix("_other")
    assert calls == 2


# =========================================================================== GET /api/orders paging (opt-in)


async def test_orders_list_pages_newest_first_when_asked(h):
    """Without parameters GET /api/orders is unchanged (every order, a JSON array). With ?limit it returns one
    page, newest first, and the next page's cursor in X-Next-Cursor; ?state filters (repeatable)."""
    o1 = await h.held("A-101")
    o2 = await h.buy("A-102")  # 249 GEL > auto-approve limit: APPROVAL_PENDING (P9)
    o3 = await h.held("A-103")
    everything = (await h.api.get("/api/orders")).json()
    assert [o["order_id"] for o in everything] == sorted([o1.order_id, o2.order_id, o3.order_id])

    r = await h.api.get("/api/orders", params={"limit": 2})
    assert r.status_code == 200
    assert [o["order_id"] for o in r.json()] == [o3.order_id, o2.order_id]
    assert r.json()[0] == next(o for o in everything if o["order_id"] == o3.order_id)  # same OrderView
    nxt = r.headers["x-next-cursor"]
    r = await h.api.get("/api/orders", params={"limit": 2, "cursor": nxt})
    assert [o["order_id"] for o in r.json()] == [o1.order_id] and "x-next-cursor" not in r.headers

    r = await h.api.get("/api/orders", params=[("limit", "10"), ("state", "HELD")])
    assert [o["order_id"] for o in r.json()] == [o3.order_id, o1.order_id]
    r = await h.api.get("/api/orders", params=[("state", "APPROVAL_PENDING")])  # state alone works too
    assert [o["order_id"] for o in r.json()] == [o2.order_id]
    assert (await h.api.get("/api/orders", params={"limit": 2, "cursor": "nope"})).status_code == 422
    assert (await h.api.get("/api/orders", params={"limit": 0})).status_code == 422


# =========================================================================== startup: database unreachable


def test_unreachable_database_says_what_to_do_without_leaking_the_password():
    import psycopg

    from daraji_backend.orchestrator.pg import connect

    with pytest.raises(psycopg.OperationalError) as err:
        connect("postgresql://postgres:s3cret-pw@127.0.0.1:1/postgres", "daraji")
    text = str(err.value)
    assert "127.0.0.1:1" in text and "supabase start" in text and "DATABASE_URL" in text
    assert "s3cret-pw" not in text


# =========================================================================== step 210 sort-order indexes


@pytest.mark.parametrize(
    ("query", "index"),
    [
        (
            "SELECT d.id FROM disputes d LEFT JOIN profiles p ON p.user_id = d.user_id "
            "ORDER BY d.created_at DESC, d.id DESC LIMIT 21",
            "disputes_created",
        ),
        ("SELECT id FROM support_tickets ORDER BY updated_at DESC, id DESC LIMIT 21", "support_tickets_updated"),
        (
            "SELECT order_id FROM orders WHERE (created_at, order_id) < (now(), 'x') "
            "ORDER BY created_at DESC, order_id DESC LIMIT 51",
            "orders_created",
        ),
    ],
)
async def test_unfiltered_lists_read_their_sort_order_index(h, query, index):
    """Operator queues without a status filter (the UI default) and GET /api/orders?limit sort by time over the
    whole table: without step 210 that is a full scan plus a sort (measured 15-30 ms at 20k-50k rows)."""
    with h.service.db.lock:
        conn = h.service.db.conn
        conn.execute("SET enable_seqscan = off")  # tiny test tables: make the planner show what it can use
        try:
            plan = "\n".join(r[0] for r in conn.execute("EXPLAIN " + query).fetchall())
        finally:
            conn.execute("RESET enable_seqscan")
    assert index in plan and "Sort" not in plan, plan
