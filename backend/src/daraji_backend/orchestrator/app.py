"""Orchestrator (port 8000): API for the UI, TBC callback, background polling and timers.

Run: uv run fastapi dev src/daraji_backend/main.py --port 8000
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from typing import Literal
from urllib.parse import urlencode

from fastapi import FastAPI, File, Form, HTTPException, Path, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field, field_validator

from daraji_backend.agent import usage
from daraji_backend.agent.inspector import LLMInspector, MockInspector
from daraji_backend.agent.llm import AnyLLM, classify_instruction, llm_status, make_llm
from daraji_backend.agent.shopper import Shopper
from daraji_backend.ap2 import keys
from daraji_backend.ap2.bundle import verify_bundle
from daraji_backend.config import BACKEND_DIR, Settings
from daraji_backend.config import settings as default_settings
from daraji_backend.contracts import MandateTerms, Order
from daraji_backend.merchants.core import MerchantCore
from daraji_backend.orchestrator.db import DB
from daraji_backend.orchestrator.merchant_client import McpMerchantClient
from daraji_backend.orchestrator.research import research_product
from daraji_backend.orchestrator.service import Daraji, ServiceError, load_active_schema
from daraji_backend.payments.tbc import TbcClient
from daraji_backend.policy.gateway import PolicyGateway

MAX_PHOTO_BYTES = 8 * 1024 * 1024
MAX_PHOTO_FILES = 6
PHOTO_TYPES = {"image/jpeg", "image/png", "image/webp"}  # anything else is refused before it is stored
MAX_CHAT_CHARS = 2000  # AI-63: after strip
SESSION_ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"  # the UI sends "web-<8 hex>"; "demo" is the default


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
    usage.set_usage_sink(db.insert_llm_call)  # AI-49: one llm_calls row per LLM call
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


def create_app(service: Daraji, shopper: Shopper | None, *, run_background: bool = True) -> FastAPI:
    async def ticker():
        while True:
            await asyncio.sleep(service.s.TBC_POLL_INTERVAL_SECONDS)
            try:
                await service.tick()
            except Exception as exc:  # the background loop must never die
                service.audit.append(None, "orchestrator", "tick_error", {"error": repr(exc)})

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI):
        task = asyncio.create_task(ticker()) if run_background else None
        yield
        if task:
            task.cancel()

    app = FastAPI(title="DARAJI orchestrator", lifespan=lifespan)
    if service.s.cors_origins:  # the Vite proxy makes CORS unnecessary in dev; this covers direct calls
        app.add_middleware(
            CORSMiddleware, allow_origins=service.s.cors_origins, allow_methods=["*"], allow_headers=["*"]
        )
    app.state.service = service

    @app.exception_handler(ServiceError)
    async def service_error(_req: Request, exc: ServiceError):
        return JSONResponse({"error": exc.message_ka}, status_code=exc.status)

    # --- UI ---
    @app.get("/", response_class=HTMLResponse)
    async def index():
        page = BACKEND_DIR / "ui" / "index.html"
        if page.exists():
            return FileResponse(page)
        return HTMLResponse("<h1>დარაჯი</h1><p>UI ჯერ არ არის. API: <a href='/docs'>/docs</a></p>")

    @app.get("/ui/return")
    async def tbc_return(order: str = ""):
        with contextlib.suppress(Exception):
            if order:
                await service.refresh_payment(order, "return")
        target = service.s.FRONTEND_URL or ""
        return RedirectResponse(f"{target}/?{urlencode({'order': order})}", status_code=303)

    @app.get("/api/health", tags=["llm"])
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
            "audit_chain_ok": ok,
            "audit_broken_at": broken,
            "llm_status": llm_status(shopper.llm) if shopper else None,  # AI-69: null in mock mode
        }

    # --- agent and mandate ---
    @app.post("/api/chat", tags=["agent"])
    async def chat(body: ChatIn):
        if not shopper:
            raise HTTPException(503, "Shopper გამორთულია (LLM_PROVIDER=mock)")
        return await shopper.chat(body.session_id, body.message, body.lang)

    @app.get("/api/chat/{session_id}/steps", tags=["agent"])
    async def chat_steps(session_id: str = Path(pattern=SESSION_ID_PATTERN), since: int = 0):
        """Live agent steps: the frontend polls once a second while POST /api/chat runs."""
        if not shopper:
            raise HTTPException(503, "Shopper გამორთულია (LLM_PROVIDER=mock)")
        return shopper.steps_since(session_id, max(since, 0))

    @app.get("/api/products/compare")
    async def compare(query: str = "", max_price: float | None = None):
        """Both merchants in one list: claimed vs real discount. No LLM needed."""
        return await service.compare_products(query, max_price)

    @app.get("/api/products/research", tags=["agent"])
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
            raise HTTPException(404, res.get("error", "NOT_FOUND"))
        return res

    @app.get("/api/mandates/{mandate_id}")
    async def get_mandate(mandate_id: str):
        m = service.db.get_mandate(mandate_id)
        if not m:
            raise HTTPException(404, "მანდატი ვერ მოიძებნა")
        return json.loads(m.model_dump_json())

    @app.post("/api/mandates")
    async def create_mandate(terms: MandateTerms):
        """Create a mandate without the agent: handy for tests and as a demo fallback."""
        return json.loads(service.propose_mandate(terms).model_dump_json())

    @app.post("/api/mandates/{mandate_id}/confirm")
    async def confirm_mandate(mandate_id: str, body: ConfirmMandateIn):
        return json.loads(service.confirm_mandate(mandate_id, body.terms).model_dump_json())

    @app.post("/api/purchase")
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
    @app.get("/api/orders")
    async def list_orders():
        return [order_view(o) for o in service.db.list_orders()]

    @app.get("/api/orders/{order_id}")
    async def get_order(order_id: str):
        return order_view(service._order(order_id))

    @app.post("/api/orders/{order_id}/approve")
    async def approve(order_id: str):
        return order_view(await service.human_approve(order_id))

    @app.post("/api/orders/{order_id}/deny")
    async def deny(order_id: str):
        return order_view(await service.human_deny(order_id))

    @app.post("/api/orders/{order_id}/refresh")
    async def refresh(order_id: str):
        return order_view(await service.refresh_payment(order_id, "manual"))

    @app.post("/api/orders/{order_id}/confirm-ok")
    async def confirm_ok(order_id: str):
        return order_view(await service.confirm_ok(order_id))

    @app.post("/api/orders/{order_id}/photos")
    async def photos(order_id: str, files: list[UploadFile] = File(...), complaint: str = Form("")):
        if len(files) > MAX_PHOTO_FILES:
            raise HTTPException(413, f"ერთ ჯერზე მაქსიმუმ {MAX_PHOTO_FILES} ფოტო")
        bad = [f.filename for f in files if (f.content_type or "") not in PHOTO_TYPES]
        if bad:
            raise HTTPException(415, f"მხოლოდ JPEG, PNG ან WebP ფოტო: {', '.join(map(str, bad))}")
        items = []
        for f in files:
            data = await f.read()
            if len(data) > MAX_PHOTO_BYTES:
                raise HTTPException(413, f"{f.filename}: ფოტო 8 მბ-ზე დიდია")
            items.append((data, f.content_type))
        res = await service.submit_photos(order_id, items, complaint)
        return {
            "order": order_view(res["order"]),
            "verdict": res["verdict"].model_dump() if res["verdict"] else None,
            "action": res["action"].model_dump(),
        }

    @app.post("/api/orders/{order_id}/offer")
    async def offer(order_id: str, body: OfferIn):
        return order_view(await service.answer_offer(order_id, body.accept))

    @app.post("/api/orders/{order_id}/human")
    async def human(order_id: str, body: HumanIn):
        return order_view(await service.human_decision(order_id, body.action, body.amount))

    @app.get("/api/orders/{order_id}/cost")
    async def order_cost(order_id: str):
        """AI-54: LLM calls tagged with this order (llm_calls); cost_usd is an estimate from agent/usage.PRICES."""
        service._order(order_id)  # 404 for an unknown order
        return {"order_id": order_id, **service.db.llm_cost(order_id)}

    @app.get("/api/orders/{order_id}/inspection", tags=["orders"])
    async def inspection(order_id: str):
        """AI-71: latest Inspector verdict with its meta (samples, agreement, degraded, provider, model)."""
        return service.inspection_detail(order_id)

    @app.get("/api/orders/{order_id}/bundle")
    async def bundle(order_id: str):
        b = service.evidence_bundle(order_id)
        return {"bundle": b, "verification": verify_bundle(b)}

    @app.get("/api/audit")
    async def audit(order_id: str | None = None, after_seq: int = 0, full: bool = False):
        """Polling: pass after_seq=<last seq seen>. full=true re-hashes the whole chain (the UI verify button)."""
        ok, broken, entries = service.audit.poll(order_id, after_seq=after_seq, full=full)  # one DB round trip
        return {"chain_ok": ok, "broken_at": broken, "entries": entries}

    # --- human oversight: kill switch (K1). Payments stop before any signing or TBC call. ---
    @app.post("/api/admin/payments")
    async def payments_switch(body: PaymentsSwitchIn):
        service.s.PAYMENTS_ENABLED = body.enabled
        service.audit.append(
            None, "human", "kill_switch_on" if not body.enabled else "kill_switch_off", {"reason": body.reason}
        )
        return {"payments_enabled": service.s.PAYMENTS_ENABLED}

    # --- demo buttons ---
    @app.post("/api/demo/reset")
    async def demo_reset():
        """Restart the demo. Old orders and audit stay in the old schema (nothing is deleted)."""
        result = await service.demo_reset()
        if shopper:
            shopper.sessions.clear()
        return result

    @app.post("/api/demo/orders/{order_id}/deliver")
    async def demo_deliver(order_id: str, body: DeliverIn):
        return order_view(await service.demo_deliver(order_id, body.damaged))

    @app.post("/api/demo/orders/{order_id}/fast-forward")
    async def demo_ff(order_id: str, body: FastForwardIn):
        return order_view(await service.fast_forward(order_id, body.timer))

    # --- TBC callback ---
    @app.post("/payments/tbc/callback")
    async def tbc_callback(request: Request):
        """Return 200 right away; never trust the body, read the status with GET."""
        try:
            body = await request.json()
        except ValueError:
            body = {}
        pay_id = body.get("PaymentId") or body.get("paymentId") or body.get("payId")
        if pay_id:
            await _safe_callback(service, pay_id)
        return JSONResponse({}, status_code=200)

    return app


async def _safe_callback(service: Daraji, pay_id: str) -> None:
    try:
        await service.on_callback(pay_id)
    except Exception as exc:
        service.audit.append(None, "payments", "tbc_callback_error", {"payId": pay_id, "error": repr(exc)})


def create_default_app() -> FastAPI:
    """uv run fastapi dev src/daraji_backend/main.py --port 8000"""
    service, shopper = build_service()
    return create_app(service, shopper)
