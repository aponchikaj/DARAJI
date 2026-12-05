"""/api/admin/* for operators (profiles.role = operator; users.auth.require_operator, 403 otherwise).

Users and roles, the dispute queue, the support queue and review moderation. All bookkeeping: money actions on a
disputed order stay on the existing human console (/api/orders/{id}/human), which goes through the Policy engine.
The older X-Admin-Token routes (/api/admin/payments, /api/demo/*) are untouched.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from daraji_backend.users import notify
from daraji_backend.users.auth import AuthUser, require_operator
from daraji_backend.users.models import (
    AdminDispute,
    AdminTicket,
    AdminUser,
    DisputeStatusIn,
    MessageIn,
    Page,
    Review,
    RoleIn,
    TicketDetail,
    TicketMessage,
    TicketStatusIn,
)
from daraji_backend.users.routes import Cursor, Limit, not_found, paged, repo_of

DISPUTE_STATUS = "^(open|under_review|resolved_refund|resolved_partial|resolved_capture|rejected|cancelled)$"
TICKET_STATUS = "^(open|waiting_user|waiting_support|closed)$"


def build_router() -> APIRouter:
    r = APIRouter(prefix="/api/admin", tags=["admin"])
    Op = Depends(require_operator)  # noqa: N806

    @r.get("/users", response_model=Page[AdminUser], summary="Users (search by email or name)")
    async def users(
        request: Request,
        _op: AuthUser = Op,
        q: str | None = Query(None, max_length=100),
        cursor: str | None = Cursor,
        limit: int = Limit,
    ):
        return paged(repo_of(request).list_profiles, q, limit, cursor)

    @r.post("/users/{user_id}/role", response_model=AdminUser, summary="Change a user's role")
    async def set_role(user_id: UUID, body: RoleIn, request: Request, op: AuthUser = Op):
        """An operator cannot change their own role (no accidental lock-out). Audited (`role_changed`)."""
        if user_id == op.user_id:
            raise HTTPException(409, "საკუთარი როლის შეცვლა შეუძლებელია")
        row = repo_of(request).set_role(user_id, body.role)
        if not row:
            raise not_found()
        request.app.state.service.audit.append(
            None, "human", "role_changed", {"user_id": str(user_id), "role": body.role, "operator": str(op.user_id)}
        )
        return row

    @r.get("/disputes", response_model=Page[AdminDispute], summary="Dispute queue")
    async def disputes(
        request: Request,
        _op: AuthUser = Op,
        status: str | None = Query(None, pattern=DISPUTE_STATUS),
        cursor: str | None = Cursor,
        limit: int = Limit,
    ):
        return paged(repo_of(request).list_disputes, None, status, limit, cursor)

    @r.post("/disputes/{dispute_id}/status", response_model=AdminDispute, summary="Move a dispute (bookkeeping)")
    async def dispute_status(dispute_id: UUID, body: DisputeStatusIn, request: Request, op: AuthUser = Op):
        """open/under_review -> under_review/resolved_*/rejected. Never moves money (use the human console)."""
        repo = repo_of(request)
        row = repo.set_dispute_status(dispute_id, body.status, body.note, op.user_id)
        if not row:
            if repo.get_dispute(dispute_id):
                raise HTTPException(409, "დავა უკვე დასრულებულია")
            raise not_found()
        notify.dispute_updated(request.app.state.service, row["user_id"], row["order_id"], row["status"])
        return repo.get_dispute(dispute_id)

    @r.get("/tickets", response_model=Page[AdminTicket], summary="Support queue")
    async def tickets(
        request: Request,
        _op: AuthUser = Op,
        status: str | None = Query(None, pattern=TICKET_STATUS),
        cursor: str | None = Cursor,
        limit: int = Limit,
    ):
        return paged(repo_of(request).list_tickets, None, status, limit, cursor)

    @r.get("/tickets/{ticket_id}", response_model=TicketDetail, summary="A ticket with its messages")
    async def ticket(ticket_id: UUID, request: Request, _op: AuthUser = Op):
        row = repo_of(request).get_ticket(ticket_id)
        if not row:
            raise not_found()
        return row

    @r.post("/tickets/{ticket_id}/messages", response_model=TicketMessage, status_code=201, summary="Reply")
    async def reply(ticket_id: UUID, body: MessageIn, request: Request, op: AuthUser = Op):
        repo = repo_of(request)
        t = repo.get_ticket(ticket_id)
        if not t:
            raise not_found()
        msg = repo.add_message(ticket_id, op.user_id, "operator", body.body, "waiting_user")
        if not msg:
            raise HTTPException(409, "მიმართვა დახურულია")
        if t["user_id"]:
            notify.support_replied(request.app.state.service, t["user_id"], ticket_id, t["subject"])
        return msg

    @r.post("/tickets/{ticket_id}/status", response_model=AdminTicket, summary="Set a ticket's status")
    async def ticket_status(ticket_id: UUID, body: TicketStatusIn, request: Request, _op: AuthUser = Op):
        row = repo_of(request).set_ticket_status(ticket_id, body.status)
        if not row:
            raise not_found()
        return row

    @r.post("/reviews/{review_id}/hide", response_model=Review, summary="Hide a review from the public pages")
    async def hide_review(review_id: UUID, request: Request, op: AuthUser = Op):
        row = repo_of(request).hide_review(review_id)
        if not row:
            raise not_found()
        request.app.state.service.audit.append(
            row["order_id"], "human", "review_hidden", {"review_id": str(review_id), "operator": str(op.user_id)}
        )
        return row

    return r
