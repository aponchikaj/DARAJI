"""Request/response models of the user platform (/api/me*, /api/admin/*, public pages).

Separate from the frozen contracts.py: these shapes belong to the web app, not to the agent/policy/payment chain.
The frontend Zod schemas follow docs/plans/platform/production-plan.md section 4.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Generic, Literal, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Locale = Literal["ka", "en"]
Role = Literal["user", "operator"]
NotificationKind = Literal[
    "order_update", "approval_needed", "inspection_result", "dispute_update", "price_alert", "support_reply", "system"
]
NOTIFICATION_KINDS: tuple[str, ...] = NotificationKind.__args__  # type: ignore[attr-defined]
Channel = Literal["in_app", "email"]
CHANNELS: tuple[str, ...] = Channel.__args__  # type: ignore[attr-defined]
DisputeReason = Literal["not_delivered", "damaged", "wrong_item", "not_as_described", "other"]
DisputeStatus = Literal[
    "open", "under_review", "resolved_refund", "resolved_partial", "resolved_capture", "rejected", "cancelled"
]
TicketCategory = Literal["order", "payment", "account", "bug", "other"]
TicketStatus = Literal["open", "waiting_user", "waiting_support", "closed"]
ConsentKind = Literal["terms", "privacy", "marketing"]

PHONE_PATTERN = r"^\+?[0-9 ()-]{5,32}$"  # same as the profiles/addresses CHECK
EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+$"
MERCHANT_ID_PATTERN = r"^[a-z0-9_]{1,40}$"
PRODUCT_ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"
SESSION_ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"  # same as orchestrator/app.py
MAX_PAGE = 100
DEFAULT_PAGE = 20

# 13-19 digits, optionally separated by single spaces or dashes: a primary account number (PAN)
CARD_NUMBER = re.compile(r"(?:\d[ -]?){12,18}\d")


def contains_card_number(value: Any) -> bool:
    """True when any string or number anywhere in `value` (dicts/lists walked) looks like a full card number."""
    if isinstance(value, bool):
        return False
    if isinstance(value, int | float):
        return bool(CARD_NUMBER.search(str(value)))
    if isinstance(value, str):
        return bool(CARD_NUMBER.search(value))
    if isinstance(value, dict):
        return any(contains_card_number(k) or contains_card_number(v) for k, v in value.items())
    if isinstance(value, list | tuple):
        return any(contains_card_number(v) for v in value)
    return False


class In(BaseModel):
    """Request body base: unknown fields are ignored (the UI may send a whole object back), strings stripped."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    next_cursor: str | None = None


# --- account ---------------------------------------------------------------


class Profile(BaseModel):
    user_id: UUID
    email: str | None
    full_name: str | None
    phone: str | None
    locale: Locale
    role: Role
    default_max_amount: float | None
    default_auto_approve_limit: float | None
    default_auto_refund_limit: float | None
    created_at: datetime


class AdminUser(Profile):
    deleted_at: datetime | None = None


class ProfilePatch(In):
    """PATCH /api/me. `role` is not a field here: a sent role is ignored."""

    full_name: str | None = Field(None, min_length=1, max_length=200)
    phone: str | None = Field(None, pattern=PHONE_PATTERN)
    locale: Locale | None = None
    default_max_amount: float | None = Field(None, gt=0, le=1e9)
    default_auto_approve_limit: float | None = Field(None, gt=0, le=1e9)
    default_auto_refund_limit: float | None = Field(None, gt=0, le=1e9)

    @field_validator("locale")
    @classmethod
    def _locale_not_null(cls, v):
        if v is None:
            raise ValueError("locale cannot be null")
        return v


class Dashboard(BaseModel):
    held_amount: float
    spent_this_month: float
    active_orders: int
    orders_by_state: dict[str, int]
    unread_notifications: int
    open_disputes: int
    open_tickets: int


class ClaimIn(In):
    session_id: str = Field(pattern=SESSION_ID_PATTERN)


class ClaimOut(BaseModel):
    mandates: int
    orders: int
    chats: int


class Conversation(BaseModel):
    session_id: str
    title: str
    updated_at: datetime
    message_count: int


class DataRequest(BaseModel):
    id: UUID
    kind: Literal["export", "delete"]
    status: Literal["pending", "done", "rejected"]
    created_at: datetime
    done_at: datetime | None


class ConsentIn(In):
    kind: ConsentKind
    version: str = Field(pattern=r"^[A-Za-z0-9._-]{1,32}$")
    granted: bool


class Consent(BaseModel):
    kind: ConsentKind
    version: str
    granted: bool
    updated_at: datetime


# --- addresses and payment methods -----------------------------------------------------


class AddressIn(In):
    label: str | None = Field(None, min_length=1, max_length=60)
    recipient: str = Field(min_length=1, max_length=120)
    phone: str | None = Field(None, pattern=PHONE_PATTERN)
    city: str = Field(min_length=1, max_length=80)
    line1: str = Field(min_length=1, max_length=200)
    line2: str | None = Field(None, max_length=200)
    postal_code: str | None = Field(None, pattern=r"^[0-9A-Za-z -]{3,10}$")
    is_default: bool = False


class AddressPatch(In):
    label: str | None = Field(None, min_length=1, max_length=60)
    recipient: str | None = Field(None, min_length=1, max_length=120)
    phone: str | None = Field(None, pattern=PHONE_PATTERN)
    city: str | None = Field(None, min_length=1, max_length=80)
    line1: str | None = Field(None, min_length=1, max_length=200)
    line2: str | None = Field(None, max_length=200)
    postal_code: str | None = Field(None, pattern=r"^[0-9A-Za-z -]{3,10}$")

    @model_validator(mode="after")
    def _required_not_null(self):
        for name in ("recipient", "city", "line1"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self


class Address(BaseModel):
    id: UUID
    label: str | None
    recipient: str
    phone: str | None
    city: str
    line1: str
    line2: str | None
    postal_code: str | None
    is_default: bool
    created_at: datetime
    updated_at: datetime


class PaymentMethodIn(In):
    """Masked card metadata only. Any 13-19 digit number anywhere in the body (any field) is refused (422)."""

    brand: str = Field(pattern=r"^[A-Za-z][A-Za-z ._-]{0,23}$")
    last4: str = Field(pattern=r"^[0-9]{4}$")
    exp_month: int = Field(ge=1, le=12)
    exp_year: int = Field(ge=2000, le=2100)
    is_default: bool = False

    @model_validator(mode="before")
    @classmethod
    def _no_card_number(cls, data: Any) -> Any:
        if contains_card_number(data):
            raise ValueError("a full card number is never accepted: send brand, last4 and expiry only")
        return data


class PaymentMethod(BaseModel):
    id: UUID
    provider: str
    brand: str
    last4: str
    exp_month: int
    exp_year: int
    is_default: bool
    created_at: datetime


# --- notifications ---------------------------------------------------------------------


class Notification(BaseModel):
    id: UUID
    kind: NotificationKind
    title: str
    body: str
    order_id: str | None
    link: str | None
    read_at: datetime | None
    created_at: datetime


class NotificationSetting(In):
    kind: NotificationKind
    channel: Channel
    enabled: bool


class NotificationSettings(In):
    items: list[NotificationSetting] = Field(max_length=len(NOTIFICATION_KINDS) * len(CHANNELS))


class ReadAllOut(BaseModel):
    updated: int


# --- watchlist ---------------------------------------------------------------------------


class WatchIn(In):
    merchant_id: str = Field(pattern=MERCHANT_ID_PATTERN)
    product_id: str = Field(pattern=PRODUCT_ID_PATTERN)
    target_price: float | None = Field(None, gt=0, le=1e9)


class WatchPatch(In):
    target_price: float | None = Field(None, gt=0, le=1e9)


class WatchItem(BaseModel):
    id: UUID
    merchant_id: str
    product_id: str
    title: str
    target_price: float | None
    last_price: float | None
    notified_at: datetime | None
    created_at: datetime
    updated_at: datetime


# --- disputes ----------------------------------------------------------------------------


class DisputeIn(In):
    order_id: str = Field(min_length=1, max_length=64)
    reason: DisputeReason
    description: str = Field("", max_length=2000)


class Dispute(BaseModel):
    id: UUID
    order_id: str
    reason: DisputeReason
    description: str
    status: DisputeStatus
    resolution_note: str | None
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AdminDispute(Dispute):
    user_id: UUID
    user_email: str | None = None
    resolved_by: UUID | None = None


class DisputeStatusIn(In):
    status: Literal["under_review", "resolved_refund", "resolved_partial", "resolved_capture", "rejected"]
    note: str | None = Field(None, max_length=2000)


# --- support -----------------------------------------------------------------------------


class TicketIn(In):
    subject: str = Field(min_length=1, max_length=200)
    category: TicketCategory = "other"
    body: str = Field(min_length=1, max_length=4000)
    order_id: str | None = Field(None, min_length=1, max_length=64)


class MessageIn(In):
    body: str = Field(min_length=1, max_length=4000)


class TicketMessage(BaseModel):
    id: UUID
    author_role: Literal["user", "operator"]
    body: str
    created_at: datetime


class Ticket(BaseModel):
    id: UUID
    subject: str
    category: TicketCategory
    order_id: str | None
    status: TicketStatus
    priority: Literal["low", "normal", "high", "urgent"]
    email: str | None
    created_at: datetime
    updated_at: datetime


class TicketDetail(Ticket):
    messages: list[TicketMessage]


class AdminTicket(Ticket):
    user_id: UUID | None


class TicketStatusIn(In):
    status: TicketStatus


class ContactIn(In):
    email: str = Field(max_length=320, pattern=EMAIL_PATTERN)
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=4000)


class ContactOut(BaseModel):
    id: UUID
    status: TicketStatus


# --- merchants and reviews -----------------------------------------------------------------


class Trust(BaseModel):
    orders: int
    blocked_injections: int
    fake_discounts: int
    fake_stock: int


class MerchantSummary(BaseModel):
    merchant_id: str
    name: str
    local: bool
    trust: Trust
    rating_avg: float | None
    rating_count: int


class PublicReview(BaseModel):
    id: UUID
    rating: int
    comment: str | None
    created_at: datetime


class MerchantDetail(MerchantSummary):
    reviews: list[PublicReview]


class ReviewIn(In):
    order_id: str = Field(min_length=1, max_length=64)
    rating: int = Field(ge=1, le=5)
    comment: str | None = Field(None, max_length=1000)


class Review(BaseModel):
    id: UUID
    merchant_id: str
    order_id: str
    rating: int
    comment: str | None
    hidden: bool
    created_at: datetime


class RoleIn(In):
    role: Role
