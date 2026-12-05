"""Public pages: shop directory with trust stats and reviews, and the contact form.

Trust stats come from data the system already records (orders and the audit log: P8 blocks, P6 fake discounts,
OUT_OF_STOCK lies). Shop names are ours (service.MERCHANT_NAMES), never merchant free text; `local` is the typed
boolean from the merchant profile tool. Reviews are shown without any author identity.
"""

from __future__ import annotations

import asyncio
import math
import time
from collections.abc import Callable

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from daraji_backend.orchestrator.service import MERCHANT_NAMES
from daraji_backend.users.auth import AuthUser, optional_user
from daraji_backend.users.models import ContactIn, ContactOut, MerchantDetail, MerchantSummary
from daraji_backend.users.routes import not_found, repo_of

PROFILE_TIMEOUT_S = 3.0
PROFILE_CACHE_S = 300.0
# trust stats scan every order and the audit log's decision/reserve_failed rows (~0.45 s at 100k orders and 400k
# audit rows, under the shared DB lock): a public, unauthenticated page must not run that per request. Ratings
# and reviews stay live (cheap, and a user expects to see their own review at once).
TRUST_CACHE_S = 60.0
CONTACT_WINDOW_S = 3600.0
REVIEWS_SHOWN = 20
EMPTY_TRUST = {"orders": 0, "blocked_injections": 0, "fake_discounts": 0, "fake_stock": 0}


def build_router(contact_per_hour: int, clock: Callable[[], float] = time.monotonic) -> APIRouter:
    from daraji_backend.orchestrator.app import SlidingWindow  # same in-memory limiter as /api/chat

    r = APIRouter(tags=["public"])
    local_cache: dict[str, tuple[float, bool]] = {}  # merchant_id -> (fetched at, local)
    contact_limit = SlidingWindow(contact_per_hour, CONTACT_WINDOW_S, clock)  # per client address; 0 = off
    trust_cache: dict[str, tuple[float, dict]] = {}  # DB schema -> (computed at, stats); demo reset = new schema
    trust_lock = asyncio.Lock()  # one computation at a time; waiters reuse its result

    async def trust_stats(request: Request) -> dict:
        schema = request.app.state.service.db.schema
        hit = trust_cache.get(schema)
        if hit and clock() - hit[0] < TRUST_CACHE_S:
            return hit[1]
        async with trust_lock:
            hit = trust_cache.get(schema)
            if hit and clock() - hit[0] < TRUST_CACHE_S:
                return hit[1]
            stats = await asyncio.to_thread(repo_of(request).trust_stats)  # off the event loop
            trust_cache.clear()  # only the active schema is ever kept
            trust_cache[schema] = (clock(), stats)
            return stats

    async def is_local(service, mid: str) -> bool:
        hit = local_cache.get(mid)
        if hit and clock() - hit[0] < PROFILE_CACHE_S:
            return hit[1]
        try:
            res = await asyncio.wait_for(service.merchant_call(mid, "get_merchant_profile", {}), PROFILE_TIMEOUT_S)
            local = isinstance(res, dict) and res.get("local") is True
        except Exception:  # noqa: BLE001 - a shop that does not answer is shown as not local
            return False
        local_cache[mid] = (clock(), local)
        return local

    async def summaries(request: Request, only: str | None = None) -> list[dict]:
        service = request.app.state.service
        mids = sorted(service.merchants) if only is None else [only]
        trust, ratings = await trust_stats(request), repo_of(request).ratings()
        locals_ = await asyncio.gather(*(is_local(service, mid) for mid in mids))
        out = []
        for mid, local in zip(mids, locals_, strict=True):
            avg, n = ratings.get(mid, (None, 0))
            out.append(
                {
                    "merchant_id": mid,
                    "name": MERCHANT_NAMES.get(mid, mid),
                    "local": local,
                    "trust": trust.get(mid, dict(EMPTY_TRUST)),
                    "rating_avg": avg,
                    "rating_count": n,
                }
            )
        return out

    @r.get("/api/merchants", response_model=list[MerchantSummary], summary="Shop directory with trust stats")
    async def merchants(request: Request):
        return await summaries(request)

    @r.get("/api/merchants/{merchant_id}", response_model=MerchantDetail, summary="One shop with recent reviews")
    async def merchant(merchant_id: str, request: Request):
        if merchant_id not in request.app.state.service.merchants:
            raise not_found()
        (summary,) = await summaries(request, merchant_id)
        return {**summary, "reviews": repo_of(request).visible_reviews(merchant_id, REVIEWS_SHOWN)}

    @r.post("/api/contact", response_model=ContactOut, status_code=201, summary="Contact form (rate limited)")
    async def contact(body: ContactIn, request: Request, user: AuthUser | None = Depends(optional_user)):
        """Creates a support ticket (linked to me when a valid Bearer token is sent). Per client address limit."""
        wait = contact_limit.hit(request.client.host if request.client else "unknown")
        if wait is not None:
            secs = max(math.ceil(wait), 1)
            return JSONResponse(
                {"detail": f"ძალიან ბევრი შეტყობინება; სცადე {secs} წამში"},
                status_code=429,
                headers={"Retry-After": str(secs)},
            )
        t = repo_of(request).create_ticket(
            user.user_id if user else None, body.email, body.subject, "other", body.body, None
        )
        return {"id": t["id"], "status": t["status"]}

    return r
