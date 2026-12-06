"""Orchestrator (port 8000): API for the UI, TBC callback, background polling and timers.

Run: uv run fastapi dev src/daraji_backend/main.py --port 8000
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import math
import secrets
import time
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Literal
from urllib.parse import urlencode

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Path, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from pydantic import BaseModel, Field, field_validator

from daraji_backend.agent import memory, usage
from daraji_backend.agent.inspector import LLMInspector, MockInspector
from daraji_backend.agent.llm import AnyLLM, classify_instruction, llm_status, make_llm
from daraji_backend.agent.shopper import Shopper
from daraji_backend.ap2 import keys
from daraji_backend.ap2.bundle import verify_bundle, verify_chain
from daraji_backend.audit.log import head_snapshot
from daraji_backend.config import BACKEND_DIR, Settings
from daraji_backend.config import settings as default_settings
from daraji_backend.contracts import MandateTerms, Order, OrderState
from daraji_backend.merchants.categories import category_options
from daraji_backend.merchants.core import MerchantCore
from daraji_backend.orchestrator import schema_pins
from daraji_backend.orchestrator.db import DB
from daraji_backend.orchestrator.merchant_client import McpMerchantClient
from daraji_backend.orchestrator.research import research_product
from daraji_backend.orchestrator.service import Daraji, ServiceError, load_active_schema
from daraji_backend.payments.tbc import TbcClient
from daraji_backend.policy.gateway import PolicyGateway
from daraji_backend.policy.injection import quarantine_product_async, scan_with_classifier
from daraji_backend.users.auth import AuthUser, jwks_verifier, optional_user
from daraji_backend.users.repo import BadCursor, UsersRepo

MAX_PHOTO_BYTES = 8 * 1024 * 1024
MAX_PHOTO_FILES = 6
PHOTO_TYPES = {"image/jpeg", "image/png", "image/webp"}  # anything else is refused before it is stored
MAX_CHAT_CHARS = 2000  # AI-63: after strip
SESSION_ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"  # the UI sends "web-<8 hex>"; "demo" is the default
CHAT_RATE_WINDOW_S = 60.0  # AI-66: CHAT_RATE_PER_SESSION / CHAT_RATE_PER_IP count messages per this window
ADMIN_AUDIT_EVERY_S = 10.0  # AI-65: at most one admin_auth_failed entry per path per this many seconds
MAX_TRACKED_KEYS = 256  # bounded in-memory maps (rate limiter, audit throttles)
MAX_COMPLAINT_CHARS = 1000  # the complaint lands in the order history and the audit entry
MAX_PHOTO_REQUEST_BYTES = MAX_PHOTO_FILES * MAX_PHOTO_BYTES + 64 * 1024  # whole multipart body, before parsing
MAX_SSE_PER_SESSION = 4  # open event streams per chat session (a tab or two, StrictMode remounts)
MAX_QUERY_CHARS = 200  # /api/products/compare?query=
MAX_ORDERS_PAGE = 200  # GET /api/orders?limit=

OPENAPI_TAGS = [  # AI-74: /docs groups every route under one of these
    {"name": "health", "description": "Liveness, payment mode, LLM status, audit chain, admin lock"},
    {"name": "agent", "description": "Chat with the Shopper, live steps, product comparison and research"},
    {"name": "mandates", "description": "Open mandates (AP2 imitation): create, read, sign"},
    {"name": "orders", "description": "Orders: approval, payment refresh, photos, offers, human console, evidence"},
    {"name": "audit", "description": "Append-only hash-chained audit log"},
    {"name": "llm", "description": "LLM cost per order (estimates)"},
    {
        "name": "admin",
        "description": "Operator controls: payments kill switch (X-Admin-Token when ADMIN_TOKEN is set); "
        "users, disputes, tickets, reviews (Bearer token, profiles.role = operator)",
    },
    {
        "name": "demo",
        "description": "Demo buttons: reset, deliver, fast-forward (X-Admin-Token when ADMIN_TOKEN is set)",
    },
    {"name": "payments", "description": "TBC Checkout callback"},
    {"name": "account", "description": "Signed-in user (Supabase Bearer token): /api/me*"},
    {"name": "public", "description": "Shop directory with trust stats, contact form"},
    {"name": "ui", "description": "Browser pages"},
]


class SlidingWindow:
    """AI-66: in-memory sliding-window rate limit, one deque of hit times per key. limit 0 = off."""

    def __init__(self, limit: int, window_s: float, clock: Callable[[], float] = time.monotonic):
        self.limit, self.window_s, self.clock = limit, window_s, clock
        self._hits: dict[str, deque[float]] = {}

    def __len__(self) -> int:
        return len(self._hits)

    def check(self, key: str) -> float | None:
        """Like hit() but records nothing (and creates no key): None = a request would be allowed now."""
        if self.limit <= 0:
            return None
        now = self.clock()
        q = self._hits.get(key)
        if q is None:
            return None
        while q and now - q[0] >= self.window_s:
            q.popleft()
        return max(self.window_s - (now - q[0]), 0.0) if len(q) >= self.limit else None

    def hit(self, key: str) -> float | None:
        """Record one request. None = allowed; otherwise seconds until a slot frees (refused hits are not recorded)."""
        wait = self.check(key)
        if self.limit <= 0 or wait is not None:
            return wait
        if len(self._hits) > MAX_TRACKED_KEYS:
            self.prune()
        self._hits.setdefault(key, deque()).append(self.clock())
        return None

    def prune(self) -> None:
        now = self.clock()
        for key in [k for k, q in self._hits.items() if not q or now - q[-1] >= self.window_s]:
            del self._hits[key]


def _throttled(seen: dict[str, float], key: str, now: float, every_s: float) -> bool:
    """True when `key` was already reported within `every_s`; otherwise remember it and return False."""
    if now - seen.get(key, -math.inf) < every_s:
        return True
    if len(seen) > MAX_TRACKED_KEYS:
        for k in [k for k, t in seen.items() if now - t >= every_s]:
            del seen[k]
    seen[key] = now
    return False


class PhotoBodyLimit:
    """413 for a photo upload whose Content-Length exceeds MAX_PHOTO_REQUEST_BYTES, before multipart parsing.

    FastAPI parses (and spools to disk) the whole form before the route runs, so the per-file checks in the
    route come too late for a huge body. Pure ASGI (no BaseHTTPMiddleware): SSE streaming is untouched.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] == "POST" and scope["path"].endswith("/photos"):
            length = dict(scope.get("headers") or []).get(b"content-length", b"")
            if length.isdigit() and int(length) > MAX_PHOTO_REQUEST_BYTES:
                res = JSONResponse({"detail": "ფოტოები ძალიან დიდია"}, status_code=413)
                return await res(scope, receive, send)
        return await self.app(scope, receive, send)


MERCHANT_ERROR_MAX_CHARS = 200


def merchant_error_detail(res: dict) -> str:
    """A merchant's error text in an HTTP detail: capped and injection-filtered; dirty or odd -> NOT_FOUND."""
    from daraji_backend.policy import injection

    text = res.get("error") if isinstance(res, dict) else None
    if not isinstance(text, str) or not text.strip():
        return "NOT_FOUND"
    text = text[:MERCHANT_ERROR_MAX_CHARS]
    return text if injection.scan(text).clean else "NOT_FOUND"


def build_service(
    s: Settings = default_settings,
    *,
    merchants=None,
    tbc_transport=None,
    inspector=None,
    llm: AnyLLM | None = None,
) -> tuple[Daraji, Shopper | None]:
    keys.ensure_all()
    db = DB(s.DATABASE_URL, load_active_schema(s))
    # AI-49: one llm_calls row per LLM call, written off the event loop (a blocking psycopg insert)
    usage.set_usage_sink(db.insert_llm_call, offload=True)
    merchants = merchants or {mid: McpMerchantClient(url) for mid, url in s.MERCHANT_URLS.items()}

    async def merchant_call(mid: str, tool: str, args: dict) -> dict:
        client = merchants.get(mid)
        return await client.call(tool, args) if client else {"ok": False, "error": "UNKNOWN_MERCHANT"}

    tbc = TbcClient(s.TBC_BASE_URL, s.TBC_API_KEY, s.TBC_CLIENT_ID, s.TBC_CLIENT_SECRET, transport=tbc_transport)
    classifier = None
    if s.INJECTION_CLASSIFIER and s.LLM_PROVIDER != "mock":
        llm = llm or make_llm(s)
        classifier = lambda text: classify_instruction(llm, text)  # noqa: E731
    gateway = PolicyGateway(
        tbc,
        db.audit,
        merchant_call,
        s.PUBLIC_BASE_URL,
        classifier=classifier,
        expiration_minutes=s.TBC_EXPIRATION_MINUTES,
    )
    if inspector is None:
        if s.LLM_PROVIDER == "mock":
            inspector = MockInspector()
        else:
            llm = llm or make_llm(s)
            catalogs = {mid: MerchantCore(mid).catalog for mid in s.MERCHANT_URLS}
            vision = make_llm(s, model=s.vision_model) if s.vision_model != llm.model else llm
            inspector = LLMInspector(
                vision, lambda mid, pid: catalogs.get(mid, {}).get(pid), samples=s.INSPECTOR_SAMPLES
            )
    # AI-47: schema drift of a merchant MCP server -> audit entry (hashes only); enforce mode blocks the merchant
    schema_pins.set_drift_handler(schema_pins.make_drift_handler(db.audit, gateway.blocked_merchants))
    service = Daraji(db, gateway, merchants, inspector, s)
    shopper = Shopper(service, llm or make_llm(s)) if s.LLM_PROVIDER != "mock" else None
    return service, shopper


# --- request bodies -------------------------------------------------------------


class ChatIn(BaseModel):
    session_id: str = Field("demo", pattern=SESSION_ID_PATTERN)
    message: str = Field(max_length=MAX_CHAT_CHARS * 2)  # hard cap before strip; the exact rule is below
    lang: Literal["ka", "en"] = "ka"  # UI language; the agent answers in the message's language, this is the fallback

    @field_validator("message")
    @classmethod
    def _message_size(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("შეტყობინება ცარიელია")
        if len(v) > MAX_CHAT_CHARS:
            raise ValueError(f"შეტყობინება ძალიან გრძელია (მაქსიმუმ {MAX_CHAT_CHARS} სიმბოლო)")
        return v


class CategoryOut(BaseModel):
    id: str
    label_ka: str
    label_en: str


class ConfirmMandateIn(BaseModel):
    terms: MandateTerms | None = None


class ManualPurchaseIn(BaseModel):
    mandate_id: str
    merchant_id: str
    product_id: str


class OfferIn(BaseModel):
    accept: bool


class HumanIn(BaseModel):
    action: str  # capture_full | capture_partial | release
    amount: float | None = None


class DeliverIn(BaseModel):
    damaged: bool = False


class PaymentsSwitchIn(BaseModel):
    enabled: bool
    reason: str = Field("", max_length=200)


class FastForwardIn(BaseModel):
    timer: str  # auto_capture | hold_expiry


def order_view(o: Order) -> dict:
    d = json.loads(
        o.model_dump_json(exclude={"checkout_jwt", "checkout_mandate_jwt", "payment_mandate_jwt", "receipts"})
    )
    d["receipts_count"] = len(o.receipts)
    return d


def create_app(
    service: Daraji,
    shopper: Shopper | None,
    *,
    run_background: bool = True,
    clock: Callable[[], float] = time.monotonic,  # tests inject a fake clock (rate limit, audit throttles)
) -> FastAPI:
    async def ticker():
        while True:
            await asyncio.sleep(service.s.TBC_POLL_INTERVAL_SECONDS)
            try:
                await service.tick()
            except Exception as exc:  # the background loop must never die
                service.audit.append(None, "orchestrator", "tick_error", {"error": repr(exc)})

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI):
        if service.s.SEARCH_MODE == "hybrid":  # AI-34/35: off by default; lexical search needs no index
            from daraji_backend.retrieval import kb
            from daraji_backend.retrieval.embed import make_embedder
            from daraji_backend.retrieval.hybrid import HybridRetriever
            from daraji_backend.retrieval.index import rebuild_indexes

            emb = make_embedder(service.s)
            service.retriever = HybridRetriever(service.db, emb, service.s.SEARCH_EMBED_TIMEOUT_S)
            service.embedder = emb
            kb.configure(service.db, emb)
            await rebuild_indexes(service.db, emb)
        task = asyncio.create_task(ticker()) if run_background else None
        try:
            yield
        finally:
            if task:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task  # a tick in flight must not outlive the app (DB closed under it)
            await usage.flush()  # llm_calls rows still in the worker pool land before the DB closes

    app = FastAPI(title="DARAJI orchestrator", lifespan=lifespan, openapi_tags=OPENAPI_TAGS)
    if service.s.cors_origins:  # the Vite proxy makes CORS unnecessary in dev; this covers direct calls
        app.add_middleware(
            CORSMiddleware, allow_origins=service.s.cors_origins, allow_methods=["*"], allow_headers=["*"]
        )
    app.add_middleware(PhotoBodyLimit)
    app.state.service = service
    app.state.token_verifier = jwks_verifier(service.s)  # Supabase access tokens; tests swap in a local key

    @app.exception_handler(ServiceError)
    async def service_error(_req: Request, exc: ServiceError):
        return JSONResponse({"error": exc.message_ka}, status_code=exc.status)

    # --- AI-65: operator token for /api/admin/* and /api/demo/*. Empty ADMIN_TOKEN = open (dev/demo). ---
    auth_audited: dict[str, float] = {}  # path -> last audit time: a bad-token loop must not flood the chain

    async def require_admin(request: Request) -> None:
        token = service.s.ADMIN_TOKEN
        if not token:
            return
        given = request.headers.get("x-admin-token", "")
        if secrets.compare_digest(given.encode(), token.encode()):
            return
        path = request.url.path
        if not _throttled(auth_audited, path, clock(), ADMIN_AUDIT_EVERY_S):
            service.audit.append(None, "orchestrator", "admin_auth_failed", {"path": path})  # never the token
        raise HTTPException(401, "ადმინისტრატორის ტოკენი არასწორია")

    admin_only = [Depends(require_admin)]

    # --- AI-66: chat rate limit per session and per client address (in memory; restart resets it) ---
    per_session = SlidingWindow(service.s.CHAT_RATE_PER_SESSION, CHAT_RATE_WINDOW_S, clock)
    per_ip = SlidingWindow(service.s.CHAT_RATE_PER_IP, CHAT_RATE_WINDOW_S, clock)
    app.state.rate_windows = {"session": per_session, "ip": per_ip}  # tests read the key counts
    limited_audited: dict[str, float] = {}

    def chat_rate_limit(session_id: str, ip: str) -> JSONResponse | None:
        # check both windows first, record only an allowed request: a refusal by one window must neither use
        # a slot of the other nor add a key to it (one IP cycling fresh session ids grew the session map)
        checks = (("session", per_session, session_id), ("ip", per_ip, ip))
        for scope, win, key in checks:
            wait = win.check(key)
            if wait is None:
                continue
            digest = hashlib.sha256(key.encode()).hexdigest()[:8]  # never the raw IP in the audit
            if not _throttled(limited_audited, f"{scope}:{digest}", clock(), CHAT_RATE_WINDOW_S):
                service.audit.append(
                    None, "orchestrator", "rate_limited", {"scope": scope, "key": digest, "limit": win.limit}
                )
            secs = max(math.ceil(wait), 1)
            return JSONResponse(
                {"detail": f"ძალიან ბევრი შეტყობინება; სცადე {secs} წამში"},
                status_code=429,
                headers={"Retry-After": str(secs)},
            )
        for _scope, win, key in checks:
            win.hit(key)
        return None

    # --- UI ---
    @app.get("/", response_class=HTMLResponse, tags=["ui"], summary="Fallback page")
    async def index():
        page = BACKEND_DIR / "ui" / "index.html"
        if page.exists():
            return FileResponse(page)
        return HTMLResponse("<h1>დარაჯი</h1><p>UI ჯერ არ არის. API: <a href='/docs'>/docs</a></p>")

    @app.get("/ui/return", tags=["ui"], summary="TBC return: redirect to the frontend")
    async def tbc_return(order: str = ""):
        with contextlib.suppress(Exception):
            if order:
                await service.refresh_payment(order, "return")
        target = service.s.FRONTEND_URL or ""
        return RedirectResponse(f"{target}/?{urlencode({'order': order})}", status_code=303)

    @app.get("/api/health", tags=["health"], summary="Health, payment mode, LLM status, admin lock")
    async def health():
        ok, broken = service.audit.verify_chain()
        return {
            "status": "ok",
            "ok": True,
            "payment_mode": service.s.PAYMENT_MODE,
            "tbc_base_url": service.s.TBC_BASE_URL,
            "llm": service.s.LLM_PROVIDER,
            "llm_fallback": service.s.LLM_FALLBACK_PROVIDER if service.s.GROQ_API_KEY else "",
            "payments_enabled": service.s.PAYMENTS_ENABLED,
            "admin_open": not service.s.ADMIN_TOKEN,  # AI-65: true = admin/demo routes need no token
            "audit_chain_ok": ok,
            "audit_broken_at": broken,
            "llm_status": llm_status(shopper.llm) if shopper else None,  # AI-69: null in mock mode
        }

    # --- agent and mandate ---
    @app.post("/api/chat", tags=["agent"], summary="Send a message to the Shopper (rate limited)")
    async def chat(body: ChatIn, request: Request, user: AuthUser | None = Depends(optional_user)):
        """A valid Bearer token links this chat, its mandates and their orders to the user (unowned rows only).
        Without a token, or with a bad one, the chat is anonymous exactly as before."""
        limited = chat_rate_limit(body.session_id, request.client.host if request.client else "unknown")
        if limited:  # before the Shopper, the LLM and Session.busy
            return limited
        if not shopper:
            raise HTTPException(503, "Shopper გამორთულია (LLM_PROVIDER=mock)")
        if user:  # earlier mandates first, so orders created in this turn inherit the owner (orders trigger)
            _claim_session(service, user, body.session_id)
        out = await shopper.chat(body.session_id, body.message, body.lang)
        if user:
            _claim_session(service, user, body.session_id)
        return out

    @app.get("/api/chat/{session_id}/steps", tags=["agent"], summary="Live agent steps")
    async def chat_steps(session_id: str = Path(pattern=SESSION_ID_PATTERN), since: int = 0):
        """Live agent steps: the frontend polls once a second while POST /api/chat runs."""
        if not shopper:
            raise HTTPException(503, "Shopper გამორთულია (LLM_PROVIDER=mock)")
        return shopper.steps_since(session_id, max(since, 0))

    @app.get("/api/chat/{session_id}", tags=["agent"], summary="Chat history for the UI")
    async def chat_history(session_id: str = Path(pattern=SESSION_ID_PATTERN)):
        """AI-68: user texts, agent replies and typed UI events per turn (no tool internals, no merchant text)."""
        if not shopper:
            raise HTTPException(503, "Shopper გამორთულია (LLM_PROVIDER=mock)")
        return shopper.history(session_id)

    @app.post("/api/chat/{session_id}/reset", tags=["agent"], summary="Forget one chat (new conversation)")
    async def chat_reset(session_id: str = Path(pattern=SESSION_ID_PATTERN)):
        """AI-68: clears the session in memory and in the DB. Orders, mandates and audit stay. 409 while busy."""
        if not shopper:
            raise HTTPException(503, "Shopper გამორთულია (LLM_PROVIDER=mock)")
        if not shopper.reset(session_id):
            return JSONResponse({"error": "აგენტი მუშაობს; დაელოდე პასუხს"}, status_code=409)
        service.audit.append(None, "human", "chat_reset", {"session": session_id})
        return {"reset": True}

    @app.get("/api/chat/{session_id}/events", tags=["agent"], summary="Live agent steps as Server-Sent Events")
    async def chat_events(
        request: Request,
        session_id: str = Path(pattern=SESSION_ID_PATTERN),
        since: int | None = None,
        last_event_id: str | None = Header(None, alias="Last-Event-ID"),
    ):
        """AI-24: text/event-stream of `step` (running/done/error) and `final` ({turn, reply, error}) events.

        `since` (or the Last-Event-ID header on reconnect) replays from that event id; without it a running
        turn is replayed from its start. Heartbeat comment every 15 s. Polling /steps keeps working.
        """
        if not shopper:
            raise HTTPException(503, "Shopper გამორთულია (LLM_PROVIDER=mock)")
        if shopper.event_hub.subscribers(session_id) >= MAX_SSE_PER_SESSION:
            return JSONResponse(
                {"detail": "ძალიან ბევრი ღია ნაკადი ამ საუბარზე"}, status_code=429, headers={"Retry-After": "5"}
            )
        if last_event_id and last_event_id.isdigit():
            since = int(last_event_id) + 1
        gen = shopper.event_hub.stream(
            session_id, max(since, 0) if since is not None else None, request.is_disconnected
        )
        return StreamingResponse(
            gen, media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
        )

    @app.get("/api/preferences/{session_id}", tags=["agent"], summary="Remembered preferences of one chat")
    async def get_preferences(session_id: str = Path(pattern=SESSION_ID_PATTERN)):
        """AI-25: allowlisted values the user explicitly stated (keyed by chat session; no user auth)."""
        return {"session_id": session_id, "preferences": memory.get_preferences(service.db, session_id)}

    @app.delete("/api/preferences/{session_id}/{key}", tags=["agent"], summary="Forget one remembered preference")
    async def delete_preference(session_id: str = Path(pattern=SESSION_ID_PATTERN), key: str = Path()):
        """AI-25: deletes one key (audited, actor human). 404 for a key outside the allowlist."""
        if key not in memory.KEYS:
            raise HTTPException(404, "ასეთი პრეფერენსი არ არსებობს")
        n = memory.delete_preference(service.db, session_id, key)
        service.audit.append(None, "human", "preference_deleted", {"session": session_id, "key": key, "deleted": n})
        return {"session_id": session_id, "key": key, "deleted": n > 0}

    @app.get("/api/products/compare", tags=["agent"], summary="Compare both merchants (claimed vs real discount)")
    async def compare(
        query: str = Query("", max_length=MAX_QUERY_CHARS), max_price: float | None = Query(None, ge=0, le=1e7)
    ):
        """Both merchants in one list: claimed vs real discount. No LLM needed."""
        return await service.compare_products(query, max_price)

    @app.get("/api/products/research", tags=["agent"], summary="Research a chosen product across shops")
    async def product_research(merchant_id: str, product_id: str, mandate_id: str | None = None):
        """The chosen product vs the same or an equivalent one at other shops (local first, then cheapest).

        No chat session here: trust comes from the audit of the last 7 days (research.liars_from_audit, AI-85)."""
        mandate = service.db.get_mandate(mandate_id) if mandate_id else None
        res = await research_product(
            service,
            merchant_id,
            product_id,
            max_amount=mandate.terms.max_amount if mandate else None,
            deadline=mandate.terms.deadline if mandate else None,
        )
        if not res.get("ok"):
            raise HTTPException(404, merchant_error_detail(res))
        return res

    @app.get("/api/categories", tags=["mandates"], summary="Product categories a mandate may allow")
    async def categories() -> list[CategoryOut]:
        """The union of the merchant catalogs' categories (sorted) with fixed Georgian/English labels.

        The agent's propose_mandate tool uses the same list; labels never come from merchant text."""
        return [CategoryOut(**c) for c in category_options()]

    @app.get("/api/mandates/{mandate_id}", tags=["mandates"], summary="Get a mandate")
    async def get_mandate(mandate_id: str):
        m = service.db.get_mandate(mandate_id)
        if not m:
            raise HTTPException(404, "მანდატი ვერ მოიძებნა")
        return json.loads(m.model_dump_json())

    @app.post("/api/mandates", tags=["mandates"], summary="Create a draft mandate")
    async def create_mandate(terms: MandateTerms, user: AuthUser | None = Depends(optional_user)):
        """Create a mandate without the agent: handy for tests and as a demo fallback.
        A valid Bearer token makes the caller its owner; without one (or with a bad one) it stays anonymous."""
        m = service.propose_mandate(terms)
        if user:
            UsersRepo(service.db).claim_mandate(user.user_id, m.mandate_id)
        return json.loads(m.model_dump_json())

    @app.post("/api/mandates/{mandate_id}/confirm", tags=["mandates"], summary="Sign (confirm) a mandate")
    async def confirm_mandate(mandate_id: str, body: ConfirmMandateIn):
        return json.loads(service.confirm_mandate(mandate_id, body.terms).model_dump_json())

    @app.post("/api/purchase", tags=["orders"], summary="Buy without the LLM (demo fallback)")
    async def manual_purchase(body: ManualPurchaseIn):
        """Buy without the LLM (demo fallback): reserve -> checkout -> request_purchase."""
        r = await service.merchant_call(body.merchant_id, "reserve", {"product_id": body.product_id, "qty": 1})
        if not r.get("ok"):
            service.audit.append(None, body.merchant_id, "reserve_failed", {"product_id": body.product_id, **r})
            return JSONResponse({"error": r.get("error"), "step": "reserve"}, status_code=409)
        co = await service.merchant_call(body.merchant_id, "create_checkout", {"reservation_id": r["reservation_id"]})
        if not co.get("ok"):
            return JSONResponse({"error": co.get("error"), "step": "checkout"}, status_code=409)
        return order_view(await service.request_purchase(body.mandate_id, co["checkout_jwt"]))

    # --- orders ---
    @app.get("/api/orders", tags=["orders"], summary="List orders (every order, or one page with ?limit)")
    async def list_orders(
        limit: int | None = Query(None, ge=1, le=MAX_ORDERS_PAGE),
        cursor: str | None = Query(None, max_length=512),
        state: list[OrderState] | None = Query(None),
    ):
        """Without `limit`: every order (optionally only these `state`s), ordered by order_id, as before.

        With `limit`: one page, newest first; the next page's cursor is in the `X-Next-Cursor` header (absent on
        the last page). The body is a JSON array of OrderView either way. The result is serialized once
        (JSONResponse) instead of being re-walked by FastAPI's encoder: the same bytes, ~1 s less at 5000 orders.
        """
        states = set(state) if state else None
        headers = {}
        if limit is None:
            orders = service.db.list_orders(states)
        else:
            try:
                orders, nxt = service.db.list_orders_page(limit, cursor, states)
            except BadCursor as exc:
                raise HTTPException(422, "არასწორი cursor") from exc
            if nxt:
                headers["X-Next-Cursor"] = nxt
        return JSONResponse([order_view(o) for o in orders], headers=headers)

    @app.get("/api/orders/{order_id}", tags=["orders"], summary="Get an order")
    async def get_order(order_id: str):
        return order_view(service._order(order_id))

    @app.post("/api/orders/{order_id}/approve", tags=["orders"], summary="Human approves a held purchase")
    async def approve(order_id: str):
        return order_view(await service.human_approve(order_id))

    @app.post("/api/orders/{order_id}/deny", tags=["orders"], summary="Human denies a purchase")
    async def deny(order_id: str):
        return order_view(await service.human_deny(order_id))

    @app.post("/api/orders/{order_id}/refresh", tags=["orders"], summary="Re-read the TBC payment status")
    async def refresh(order_id: str):
        return order_view(await service.refresh_payment(order_id, "manual"))

    @app.post("/api/orders/{order_id}/confirm-ok", tags=["orders"], summary="Buyer accepts the delivery (full capture)")
    async def confirm_ok(order_id: str):
        return order_view(await service.confirm_ok(order_id))

    @app.post("/api/orders/{order_id}/photos", tags=["orders"], summary="Upload delivery photos for inspection")
    async def photos(
        order_id: str,
        files: list[UploadFile] = File(...),
        complaint: str = Form("", max_length=MAX_COMPLAINT_CHARS),
    ):
        if len(files) > MAX_PHOTO_FILES:
            raise HTTPException(413, f"ერთ ჯერზე მაქსიმუმ {MAX_PHOTO_FILES} ფოტო")
        bad = [f.filename for f in files if (f.content_type or "") not in PHOTO_TYPES]
        if bad:
            raise HTTPException(415, f"მხოლოდ JPEG, PNG ან WebP ფოტო: {', '.join(map(str, bad))}")
        items = []
        for f in files:
            data = await f.read(MAX_PHOTO_BYTES + 1)  # never the whole (possibly huge) part in memory
            if len(data) > MAX_PHOTO_BYTES:
                raise HTTPException(413, f"{f.filename}: ფოტო 8 მბ-ზე დიდია")
            items.append((data, f.content_type))
        res = await service.submit_photos(order_id, items, complaint)
        return {
            "order": order_view(res["order"]),
            "verdict": res["verdict"].model_dump() if res["verdict"] else None,
            "action": res["action"].model_dump(),
        }

    @app.post("/api/orders/{order_id}/offer", tags=["orders"], summary="Answer the partial-capture offer")
    async def offer(order_id: str, body: OfferIn):
        return order_view(await service.answer_offer(order_id, body.accept))

    @app.post(
        "/api/orders/{order_id}/human", tags=["orders"], summary="Human console decision (capture, partial, release)"
    )
    async def human(order_id: str, body: HumanIn):
        return order_view(await service.human_decision(order_id, body.action, body.amount))

    @app.get("/api/llm/usage", tags=["llm"], summary="LLM usage by provider/model/purpose (estimate)")
    async def llm_usage(hours: float = Query(24, gt=0, le=24 * 30)):
        """AI-70: calls, tokens, estimated cost, fallback rate and p95 latency over the last `hours`."""
        since = datetime.now(UTC) - timedelta(hours=hours)
        by = service.db.llm_usage(since)
        keys = ("calls", "ok_calls", "tokens_in", "tokens_out", "fallback_calls")
        totals = {k: sum(r[k] for r in by) for k in keys} | {"cost_usd": round(sum(r["cost_usd"] for r in by), 6)}
        return {"since": since.isoformat(timespec="seconds"), "hours": hours, "by": by, "totals": totals}

    @app.get("/api/chat/{session_id}/cost", tags=["llm"], summary="LLM cost for one chat session (estimate)")
    async def chat_cost(session_id: str = Path(pattern=SESSION_ID_PATTERN)):
        """AI-70: the session's LLM calls from llm_calls (cost_usd is an estimate from agent/usage.PRICES)."""
        return {"session_id": session_id, **service.db.session_usage(session_id)}

    @app.get(
        "/api/products/{merchant_id}/{product_id}", tags=["agent"], summary="Product detail for the UI (sanitized)"
    )
    async def product_detail(merchant_id: str, product_id: str):
        """AI-72: typed fields; the description only after the injection filter, else description_quarantined."""
        if merchant_id not in service.merchants:
            raise HTTPException(404, "ასეთი მაღაზია არ არსებობს")
        res = await service.merchant_call(merchant_id, "get_product", {"product_id": product_id})
        if not res.get("ok", True) or "price" not in res:
            raise HTTPException(404, merchant_error_detail(res))
        product = await quarantine_product_async(res, service.gateway.classifier)
        return {"merchant_id": merchant_id, **product}

    @app.get(
        "/api/products/{merchant_id}/promo/{promo_id}", tags=["agent"], summary="Promo terms for the UI (sanitized)"
    )
    async def promo_detail(merchant_id: str, promo_id: str):
        """AI-72: typed promo fields; the free text only after the injection filter."""
        if merchant_id not in service.merchants:
            raise HTTPException(404, "ასეთი მაღაზია არ არსებობს")
        res = await service.merchant_call(merchant_id, "get_promo_terms", {"promo_id": promo_id})
        if not res.get("ok"):
            raise HTTPException(404, merchant_error_detail(res))
        keys = ("promo_id", "cashback_percent", "min_amount", "eligible_cards", "excluded_categories", "valid_until")
        out = {"merchant_id": merchant_id, **{k: res.get(k) for k in keys}}
        check = await scan_with_classifier(res.get("text"), service.gateway.classifier)
        if check.clean:
            out["text"] = res.get("text") or ""
        else:
            out["text_quarantined"] = True
        return out

    @app.get("/api/orders/{order_id}/cost", tags=["llm"], summary="LLM cost for one order (estimate)")
    async def order_cost(order_id: str):
        """AI-54: LLM calls tagged with this order (llm_calls); cost_usd is an estimate from agent/usage.PRICES."""
        service._order(order_id)  # 404 for an unknown order
        return {"order_id": order_id, **service.db.llm_cost(order_id)}

    @app.get("/api/orders/{order_id}/inspection", tags=["orders"], summary="Latest Inspector verdict and its meta")
    async def inspection(order_id: str):
        """AI-71: latest Inspector verdict with its meta (samples, agreement, degraded, provider, model)."""
        return service.inspection_detail(order_id)

    @app.get("/api/orders/{order_id}/bundle", tags=["orders"], summary="AP2 evidence bundle and its verification")
    async def bundle(order_id: str):
        b = service.evidence_bundle(order_id)
        return {"bundle": b, "verification": verify_bundle(b)}

    @app.get("/api/orders/{order_id}/verify", tags=["orders"], summary="Verify the AP2 evidence chain link by link")
    async def verify_evidence(order_id: str):
        """AI-44: independent per-link checks (signatures, hashes, amounts, mandate bounds, TBC extra, audit chain).

        Read-only: no jti is consumed and no audit row is written. TBC is asked (GET) for the payment's `extra`.
        """
        from daraji_backend.payments.tbc import TbcError

        order = service._order(order_id)  # 404 for an unknown order
        b = service.evidence_bundle(order_id)
        mandate = service.db.get_mandate(order.mandate_id)
        ctx: dict = {
            "mandate_status": mandate.status if mandate else "missing",
            "needed_approval": order.decision.outcome == "NEEDS_APPROVAL" if order.decision else None,
        }
        if order.pay_id:
            try:
                payment = await service.gateway._tbc.get_payment(order.pay_id)
                ctx["tbc_extra"] = payment.raw.get("extra")
            except TbcError:
                ctx["tbc_error"] = True
        ctx["chain_ok"], ctx["chain_broken_at"] = service.audit.verify_chain(full=True)
        return verify_chain(b, ctx)

    @app.get("/api/audit/head", tags=["audit"], summary="Audit chain head, newest signed checkpoint, anchor check")
    async def audit_head_route():
        """Copy `hash` somewhere the system cannot rewrite (README, commit, video) to anchor the chain."""
        return head_snapshot(service.audit, verify_limit=50)

    @app.get("/api/audit", tags=["audit"], summary="Audit entries and chain check")
    async def audit(order_id: str | None = None, after_seq: int = 0, full: bool = False):
        """Polling: pass after_seq=<last seq seen>. full=true re-hashes the whole chain (the UI verify button)."""
        ok, broken, entries = service.audit.poll(order_id, after_seq=after_seq, full=full)  # one DB round trip
        return {"chain_ok": ok, "broken_at": broken, "entries": entries}

    # --- human oversight: kill switch (K1). Payments stop before any signing or TBC call. ---
    @app.post("/api/admin/payments", tags=["admin"], summary="Payments kill switch", dependencies=admin_only)
    async def payments_switch(body: PaymentsSwitchIn):
        service.s.PAYMENTS_ENABLED = body.enabled
        service.audit.append(
            None, "human", "kill_switch_on" if not body.enabled else "kill_switch_off", {"reason": body.reason}
        )
        return {"payments_enabled": service.s.PAYMENTS_ENABLED}

    # --- demo buttons ---
    @app.post("/api/demo/reset", tags=["demo"], summary="Restart the demo (new schema)", dependencies=admin_only)
    async def demo_reset():
        """Restart the demo. Old orders and audit stay in the old schema (nothing is deleted)."""
        result = await service.demo_reset()
        if shopper:
            shopper.sessions.clear()
            usage.reset_session_costs()  # per-chat budget counters belong to the old schema
        return result

    @app.post(
        "/api/demo/orders/{order_id}/deliver", tags=["demo"], summary="Mark an order delivered", dependencies=admin_only
    )
    async def demo_deliver(order_id: str, body: DeliverIn):
        return order_view(await service.demo_deliver(order_id, body.damaged))

    @app.post(
        "/api/demo/orders/{order_id}/fast-forward",
        tags=["demo"],
        summary="Fast-forward a settlement timer",
        dependencies=admin_only,
    )
    async def demo_ff(order_id: str, body: FastForwardIn):
        return order_view(await service.fast_forward(order_id, body.timer))

    # --- TBC callback ---
    @app.post("/payments/tbc/callback", tags=["payments"], summary="TBC callback (re-reads the status with GET)")
    async def tbc_callback(request: Request):
        """Return 200 right away; never trust the body, read the status with GET."""
        try:
            body = await request.json()
        except ValueError:
            body = {}
        if not isinstance(body, dict):  # a JSON list/string/number must not turn into a 500
            body = {}
        pay_id = body.get("PaymentId") or body.get("paymentId") or body.get("payId")
        if isinstance(pay_id, str) and 0 < len(pay_id) <= 128:
            await _safe_callback(service, pay_id)
        return JSONResponse({}, status_code=200)

    # --- user platform: /api/me*, operator queues, public shop pages (users/) ---
    from daraji_backend.users import admin_routes, public_routes, routes

    app.include_router(routes.build_router())
    app.include_router(admin_routes.build_router())
    app.include_router(public_routes.build_router(service.s.CONTACT_RATE_PER_IP, clock))
    return app


def _claim_session(service: Daraji, user: AuthUser, session_id: str) -> None:
    """Link the chat's unowned rows to the signed-in user. Never fails the chat turn."""
    try:
        UsersRepo(service.db).claim_session(user.user_id, session_id)
    except Exception as exc:  # noqa: BLE001
        service.audit.append(None, "orchestrator", "claim_failed", {"session": session_id, "error": type(exc).__name__})


async def _safe_callback(service: Daraji, pay_id: str) -> None:
    try:
        await service.on_callback(pay_id)
    except Exception as exc:
        service.audit.append(None, "payments", "tbc_callback_error", {"payId": pay_id, "error": repr(exc)})


def create_default_app() -> FastAPI:
    """uv run fastapi dev src/daraji_backend/main.py --port 8000"""
    service, shopper = build_service()
    return create_app(service, shopper)
