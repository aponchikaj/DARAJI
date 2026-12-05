"""/api/me*: the signed-in user's account, orders, mandates, chats, address book, cards, notifications,
watchlist, disputes, support tickets and reviews (docs/plans/platform/production-plan.md section 4).

Every route needs a valid Bearer token (users.auth.current_user, 401 otherwise). Ownership is enforced in SQL
(users.repo); another user's row answers 404. Nothing here moves money: a dispute is bookkeeping plus an audit
entry, and refunds or captures still go through the human console and the Policy engine.
"""

from __future__ import annotations

import asyncio
import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from daraji_backend.contracts import Order, OrderState
from daraji_backend.policy.injection import quarantine_product_async
from daraji_backend.users.auth import AuthUser, current_user
from daraji_backend.users.models import (
    CHANNELS,
    DEFAULT_PAGE,
    MAX_PAGE,
    NOTIFICATION_KINDS,
    Address,
    AddressIn,
    AddressPatch,
    ClaimIn,
    ClaimOut,
    Consent,
    ConsentIn,
    Conversation,
    Dashboard,
    DataRequest,
    Dispute,
    DisputeIn,
    MessageIn,
    Notification,
    NotificationSettings,
    Page,
    PaymentMethod,
    PaymentMethodIn,
    Profile,
    ProfilePatch,
    ReadAllOut,
    Review,
    ReviewIn,
    Ticket,
    TicketDetail,
    TicketIn,
    TicketMessage,
    WatchIn,
    WatchItem,
    WatchPatch,
)
from daraji_backend.users.repo import CAPTURED_STATES, DISPUTABLE_STATES, BadCursor, Conflict, UsersRepo

NOT_FOUND = "ვერ მოიძებნა"
MERCHANT_TIMEOUT_S = 5.0

Limit = Query(DEFAULT_PAGE, ge=1, le=MAX_PAGE)
Cursor = Query(None, max_length=512)


def repo_of(request: Request) -> UsersRepo:
    return UsersRepo(request.app.state.service.db)


def not_found() -> HTTPException:
    return HTTPException(404, NOT_FOUND)


def paged(call, *args) -> dict:
    try:
        rows, next_cursor = call(*args)
    except BadCursor as exc:
        raise HTTPException(422, "არასწორი cursor") from exc
    return {"items": rows, "next_cursor": next_cursor}


def order_view_of(data: dict) -> dict:
    from daraji_backend.orchestrator.app import order_view  # the same OrderView as /api/orders/{id}

    return order_view(Order.model_validate(data))


def build_router() -> APIRouter:
    r = APIRouter(prefix="/api/me", tags=["account"])
    Me = Depends(current_user)  # noqa: N806

    # --- account ---------------------------------------------------------------------------
    @r.get("", response_model=Profile, summary="My profile (created on the first call)")
    async def me(user: AuthUser = Me):
        return user.profile

    @r.patch("", response_model=Profile, summary="Update my profile (role is not writable)")
    async def patch_me(body: ProfilePatch, request: Request, user: AuthUser = Me):
        return repo_of(request).update_profile(user.user_id, body.model_dump(exclude_unset=True))

    @r.get("/dashboard", response_model=Dashboard, summary="Money held, spent this month, counters")
    async def dashboard(request: Request, user: AuthUser = Me):
        return repo_of(request).dashboard(user.user_id)

    @r.post("/claim", response_model=ClaimOut, summary="Link my anonymous chat session (and its mandates, orders)")
    async def claim(body: ClaimIn, request: Request, user: AuthUser = Me):
        return repo_of(request).claim_session(user.user_id, body.session_id)

    @r.get("/orders", response_model=Page[dict], summary="My orders (OrderView), newest first")
    async def my_orders(
        request: Request,
        user: AuthUser = Me,
        state: OrderState | None = None,
        cursor: str | None = Cursor,
        limit: int = Limit,
    ):
        out = paged(repo_of(request).list_orders, user.user_id, state.value if state else None, limit, cursor)
        out["items"] = [order_view_of(row["data"]) for row in out["items"]]
        return out

    @r.get("/mandates", response_model=Page[dict], summary="My mandates (spending rules), newest first")
    async def my_mandates(
        request: Request,
        user: AuthUser = Me,
        status: str | None = Query(None, pattern="^(draft|active|closed)$"),
        cursor: str | None = Cursor,
        limit: int = Limit,
    ):
        out = paged(repo_of(request).list_mandates, user.user_id, status, limit, cursor)
        out["items"] = [row["data"] for row in out["items"]]
        return out

    @r.get("/conversations", response_model=Page[Conversation], summary="My past agent chats")
    async def conversations(request: Request, user: AuthUser = Me, cursor: str | None = Cursor, limit: int = Limit):
        return paged(repo_of(request).list_conversations, user.user_id, limit, cursor)

    @r.get("/export", summary="Download every row I own (JSON); recorded as an export request")
    async def export(request: Request, user: AuthUser = Me):
        repo = repo_of(request)
        repo.record_export(user.user_id)
        data = repo.export(user.user_id)
        data["orders"] = [order_view_of(o) for o in data["orders"]]
        return JSONResponse(
            jsonable_encoder(data),
            headers={"Content-Disposition": 'attachment; filename="daraji-export.json"'},
        )

    @r.post("/delete", response_model=DataRequest, status_code=202, summary="Request account deletion")
    async def delete_account(request: Request, user: AuthUser = Me):
        repo = repo_of(request)
        if repo.has_money_held(user.user_id):
            raise HTTPException(409, "შეკვეთაზე თანხა ჯერ კიდევ დაბლოკილია: წაშლა მისი დასრულების შემდეგ")
        row = repo.request_delete(user.user_id)
        request.app.state.service.audit.append(
            None, "human", "account_delete_requested", {"request_id": str(row["id"])}
        )
        return row

    @r.get("/consents", response_model=dict, summary="My consents (terms, privacy, marketing)")
    async def consents(request: Request, user: AuthUser = Me):
        return {"items": [Consent.model_validate(c) for c in repo_of(request).list_consents(user.user_id)]}

    @r.put("/consents", response_model=Consent, summary="Grant or withdraw one consent version")
    async def set_consent(body: ConsentIn, request: Request, user: AuthUser = Me):
        ip = request.client.host if request.client else None
        return repo_of(request).set_consent(user.user_id, body.kind, body.version, body.granted, ip)

    # --- addresses -----------------------------------------------------------------------------
    @r.get("/addresses", response_model=Page[Address], summary="My address book")
    async def addresses(request: Request, user: AuthUser = Me, cursor: str | None = Cursor, limit: int = Limit):
        return paged(repo_of(request).list_addresses, user.user_id, limit, cursor)

    @r.post("/addresses", response_model=Address, status_code=201, summary="Add an address (first = default)")
    async def add_address(body: AddressIn, request: Request, user: AuthUser = Me):
        return repo_of(request).add_address(user.user_id, body.model_dump())

    @r.patch("/addresses/{address_id}", response_model=Address, summary="Edit an address")
    async def patch_address(address_id: UUID, body: AddressPatch, request: Request, user: AuthUser = Me):
        row = repo_of(request).update_address(user.user_id, address_id, body.model_dump(exclude_unset=True))
        if not row:
            raise not_found()
        return row

    @r.delete("/addresses/{address_id}", status_code=204, summary="Delete an address")
    async def delete_address(address_id: UUID, request: Request, user: AuthUser = Me):
        if not repo_of(request).delete_address(user.user_id, address_id):
            raise not_found()
        return Response(status_code=204)

    @r.post("/addresses/{address_id}/default", response_model=Address, summary="Make this my default address")
    async def default_address(address_id: UUID, request: Request, user: AuthUser = Me):
        row = repo_of(request).set_default_address(user.user_id, address_id)
        if not row:
            raise not_found()
        return row

    # --- payment methods (masked metadata only) ------------------------------------------------------
    @r.get("/payment-methods", response_model=Page[PaymentMethod], summary="My saved cards (masked)")
    async def payment_methods(request: Request, user: AuthUser = Me, cursor: str | None = Cursor, limit: int = Limit):
        return paged(repo_of(request).list_payment_methods, user.user_id, limit, cursor)

    @r.post("/payment-methods", response_model=PaymentMethod, status_code=201, summary="Save card metadata")
    async def add_payment_method(body: PaymentMethodIn, request: Request, user: AuthUser = Me):
        """brand, last4, exp_month, exp_year only. A 13-19 digit number anywhere in the body is refused (422)."""
        return repo_of(request).add_payment_method(user.user_id, body.model_dump())

    @r.delete("/payment-methods/{pm_id}", status_code=204, summary="Remove a saved card")
    async def delete_payment_method(pm_id: UUID, request: Request, user: AuthUser = Me):
        if not repo_of(request).delete_payment_method(user.user_id, pm_id):
            raise not_found()
        return Response(status_code=204)

    @r.post("/payment-methods/{pm_id}/default", response_model=PaymentMethod, summary="Make this my default card")
    async def default_payment_method(pm_id: UUID, request: Request, user: AuthUser = Me):
        row = repo_of(request).set_default_payment_method(user.user_id, pm_id)
        if not row:
            raise not_found()
        return row

    # --- notifications -------------------------------------------------------------------------------
    @r.get("/notifications", response_model=Page[Notification], summary="My notifications, newest first")
    async def notifications(
        request: Request, user: AuthUser = Me, unread: bool = False, cursor: str | None = Cursor, limit: int = Limit
    ):
        return paged(repo_of(request).list_notifications, user.user_id, unread, limit, cursor)

    @r.post("/notifications/read-all", response_model=ReadAllOut, summary="Mark every notification read")
    async def read_all(request: Request, user: AuthUser = Me):
        return {"updated": repo_of(request).read_all_notifications(user.user_id)}

    @r.post("/notifications/{notification_id}/read", response_model=Notification, summary="Mark one read")
    async def read_one(notification_id: UUID, request: Request, user: AuthUser = Me):
        row = repo_of(request).read_notification(user.user_id, notification_id)
        if not row:
            raise not_found()
        return row

    def settings_matrix(repo: UsersRepo, user_id: UUID) -> dict:
        saved = repo.notification_settings(user_id)
        return {
            "items": [
                {"kind": k, "channel": c, "enabled": saved.get((k, c), c == "in_app")}
                for k in NOTIFICATION_KINDS
                for c in CHANNELS
            ]
        }

    @r.get("/notification-settings", response_model=NotificationSettings, summary="Which notifications I get")
    async def notification_settings(request: Request, user: AuthUser = Me):
        """Every kind x channel; defaults: in_app on, email off (email delivery is not wired yet)."""
        return settings_matrix(repo_of(request), user.user_id)

    @r.put("/notification-settings", response_model=NotificationSettings, summary="Change notification settings")
    async def put_notification_settings(body: NotificationSettings, request: Request, user: AuthUser = Me):
        repo = repo_of(request)
        repo.set_notification_settings(user.user_id, [it.model_dump() for it in body.items])
        return settings_matrix(repo, user.user_id)

    # --- watchlist ---------------------------------------------------------------------------------------
    @r.get("/watchlist", response_model=Page[WatchItem], summary="My saved products and price alerts")
    async def watchlist(request: Request, user: AuthUser = Me, cursor: str | None = Cursor, limit: int = Limit):
        return paged(repo_of(request).list_watchlist, user.user_id, limit, cursor)

    @r.post("/watchlist", response_model=WatchItem, status_code=201, summary="Save a product (title, price from shop)")
    async def add_watch(body: WatchIn, request: Request, user: AuthUser = Me):
        """Title and price come from the merchant catalog; the name passes the injection filter first."""
        service = request.app.state.service
        if body.merchant_id not in service.merchants:
            raise not_found()
        try:
            res = await asyncio.wait_for(
                service.merchant_call(body.merchant_id, "get_product", {"product_id": body.product_id}),
                MERCHANT_TIMEOUT_S,
            )
        except Exception as exc:  # noqa: BLE001 - shop down or slow
            raise HTTPException(502, "მაღაზია მიუწვდომელია") from exc
        if not isinstance(res, dict) or not res.get("ok", True) or "price" not in res:
            raise not_found()
        product = await quarantine_product_async(res, service.gateway.classifier)
        try:
            price = float(product.get("price"))
        except (TypeError, ValueError):
            price = None
        title = str(product.get("name") or body.product_id)
        try:
            return repo_of(request).add_watch(
                user.user_id, body.merchant_id, body.product_id, title, body.target_price, price
            )
        except Conflict as exc:
            raise HTTPException(409, "ეს პროდუქტი უკვე შენახულია") from exc

    @r.patch("/watchlist/{watch_id}", response_model=WatchItem, summary="Change the target price")
    async def patch_watch(watch_id: UUID, body: WatchPatch, request: Request, user: AuthUser = Me):
        row = repo_of(request).update_watch(user.user_id, watch_id, body.target_price)
        if not row:
            raise not_found()
        return row

    @r.delete("/watchlist/{watch_id}", status_code=204, summary="Remove a saved product")
    async def delete_watch(watch_id: UUID, request: Request, user: AuthUser = Me):
        if not repo_of(request).delete_watch(user.user_id, watch_id):
            raise not_found()
        return Response(status_code=204)

    # --- disputes ------------------------------------------------------------------------------------------
    @r.get("/disputes", response_model=Page[Dispute], summary="My delivery claims")
    async def disputes(request: Request, user: AuthUser = Me, cursor: str | None = Cursor, limit: int = Limit):
        return paged(repo_of(request).list_disputes, user.user_id, None, limit, cursor)

    @r.post("/disputes", response_model=Dispute, status_code=201, summary="Open a claim about a delivery")
    async def open_dispute(body: DisputeIn, request: Request, user: AuthUser = Me):
        """Only my order, only in HELD/INSPECTING/HUMAN_REVIEW/CAPTURED/PARTIAL_CAPTURED, one open per order.
        Bookkeeping + audit entry `dispute_opened`; it never moves money."""
        repo = repo_of(request)
        order = repo.owned_order(user.user_id, body.order_id)
        if not order:
            raise not_found()
        if order["state"] not in DISPUTABLE_STATES:
            raise HTTPException(409, "ამ მდგომარეობაში დავის გახსნა შეუძლებელია")
        try:
            return repo.open_dispute(user.user_id, body.order_id, body.reason, body.description)
        except Conflict as exc:
            raise HTTPException(409, "ამ შეკვეთაზე დავა უკვე ღიაა") from exc

    @r.get("/disputes/{dispute_id}", response_model=Dispute, summary="One of my claims")
    async def get_dispute(dispute_id: UUID, request: Request, user: AuthUser = Me):
        row = repo_of(request).get_dispute(dispute_id, user.user_id)
        if not row:
            raise not_found()
        return row

    @r.post("/disputes/{dispute_id}/cancel", response_model=Dispute, summary="Withdraw my claim")
    async def cancel_dispute(dispute_id: UUID, request: Request, user: AuthUser = Me):
        repo = repo_of(request)
        row = repo.cancel_dispute(user.user_id, dispute_id)
        if row:
            return row
        if repo.get_dispute(dispute_id, user.user_id):
            raise HTTPException(409, "დავა უკვე დასრულებულია")
        raise not_found()

    # --- support -------------------------------------------------------------------------------------------
    @r.get("/tickets", response_model=Page[Ticket], summary="My support tickets")
    async def tickets(
        request: Request,
        user: AuthUser = Me,
        status: str | None = Query(None, pattern="^(open|waiting_user|waiting_support|closed)$"),
        cursor: str | None = Cursor,
        limit: int = Limit,
    ):
        return paged(repo_of(request).list_tickets, user.user_id, status, limit, cursor)

    @r.post("/tickets", response_model=Ticket, status_code=201, summary="Open a support ticket")
    async def create_ticket(body: TicketIn, request: Request, user: AuthUser = Me):
        repo = repo_of(request)
        if body.order_id and not repo.owned_order(user.user_id, body.order_id):
            raise not_found()
        return repo.create_ticket(user.user_id, user.email, body.subject, body.category, body.body, body.order_id)

    @r.get("/tickets/{ticket_id}", response_model=TicketDetail, summary="A ticket with its messages")
    async def get_ticket(ticket_id: UUID, request: Request, user: AuthUser = Me):
        row = repo_of(request).get_ticket(ticket_id, user.user_id)
        if not row:
            raise not_found()
        return row

    @r.post("/tickets/{ticket_id}/messages", response_model=TicketMessage, status_code=201, summary="Reply")
    async def ticket_message(ticket_id: UUID, body: MessageIn, request: Request, user: AuthUser = Me):
        repo = repo_of(request)
        if not repo.get_ticket(ticket_id, user.user_id):
            raise not_found()
        msg = repo.add_message(ticket_id, user.user_id, "user", body.body, "waiting_support")
        if not msg:
            raise HTTPException(409, "მიმართვა დახურულია")
        return msg

    @r.post("/tickets/{ticket_id}/close", response_model=Ticket, summary="Close my ticket")
    async def close_ticket(ticket_id: UUID, request: Request, user: AuthUser = Me):
        row = repo_of(request).set_ticket_status(ticket_id, "closed", user.user_id)
        if not row:
            raise not_found()
        return row

    # --- reviews -------------------------------------------------------------------------------------------
    @r.post("/reviews", response_model=Review, status_code=201, summary="Rate the shop of a finished order")
    async def add_review(body: ReviewIn, request: Request, user: AuthUser = Me):
        """My order, CAPTURED or PARTIAL_CAPTURED, one review per order."""
        repo = repo_of(request)
        order = repo.owned_order(user.user_id, body.order_id)
        if not order:
            raise not_found()
        if order["state"] not in CAPTURED_STATES:
            raise HTTPException(409, "შეფასება მხოლოდ დასრულებულ შეკვეთაზე")
        data = order["data"] if isinstance(order["data"], dict) else json.loads(order["data"])
        try:
            return repo.add_review(user.user_id, body.order_id, data["merchant_id"], body.rating, body.comment)
        except Conflict as exc:
            raise HTTPException(409, "ეს შეკვეთა უკვე შეფასებულია") from exc

    return r
