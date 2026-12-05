"""All shared contracts in one place. Frozen once agreed; changes need both Nika and Jaba."""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class OrderState(StrEnum):
    MANDATE_SET = "MANDATE_SET"
    CHECKOUT_READY = "CHECKOUT_READY"
    APPROVAL_PENDING = "APPROVAL_PENDING"
    PAYMENT_CREATED = "PAYMENT_CREATED"
    HELD = "HELD"
    INSPECTING = "INSPECTING"
    CAPTURED = "CAPTURED"
    PARTIAL_CAPTURED = "PARTIAL_CAPTURED"
    RELEASED = "RELEASED"
    HUMAN_REVIEW = "HUMAN_REVIEW"
    PAYMENT_FAILED = "PAYMENT_FAILED"
    DENIED = "DENIED"


TERMINAL_STATES = {OrderState.CAPTURED, OrderState.PARTIAL_CAPTURED, OrderState.RELEASED}


# --- AP2 -----------------------------------------------------------------


class MandateTerms(BaseModel):
    """Open mandate constraints (our schema; AP2 v0.2 leaves constraint types as an extension point)."""

    max_amount: float = Field(gt=0)
    currency: str = "GEL"
    categories: list[str] = ["headphones", "accessories"]
    deadline: date
    auto_approve_limit: float = 150.0
    auto_refund_limit: float = 300.0
    require_cashback: bool = False
    description_ka: str = ""


class OpenMandate(BaseModel):
    mandate_id: str
    terms: MandateTerms
    jwt: str | None = None  # signed by the user after confirmation
    status: Literal["draft", "active", "closed"] = "draft"
    created_at: datetime


class CheckoutItem(BaseModel):
    product_id: str
    name: str
    category: str
    qty: int = 1
    unit_price: float
    old_price: float | None = None


class CheckoutClaims(BaseModel):
    """Payload of the merchant-signed checkout JWT."""

    checkout_id: str
    merchant_id: str
    items: list[CheckoutItem]
    total: float
    currency: str = "GEL"
    delivery_by: date
    reservation_id: str
    promo_id: str | None = None


# --- Policy ----------------------------------------------------------------

Outcome = Literal["ALLOW", "NEEDS_APPROVAL", "DENY"]


class RuleResult(BaseModel):
    code: str  # P1..P10
    ok: bool
    on_fail: Outcome
    reason_ka: str = ""


class Decision(BaseModel):
    outcome: Outcome
    failed_rules: list[str]
    reasons_ka: list[str]  # for the user, in Georgian
    rules: list[RuleResult] = []


# --- Inspector ----------------------------------------------------------------


class Verdict(BaseModel):
    product_match: Literal["match", "mismatch", "cannot_tell"]
    damage: Literal["none", "minor", "major", "cannot_tell"]
    evidence_quality: Literal["clear", "unclear"]
    confidence: float = Field(ge=0, le=1)
    findings_ka: list[str] = []
    missing_evidence_ka: list[str] = []


SettlementKind = Literal[
    "capture_full", "capture_partial", "release", "human_review", "offer_discount", "ask_more_evidence"
]


class SettlementAction(BaseModel):
    kind: SettlementKind
    amount: float | None = None  # for capture_partial / offer_discount
    reasons_ka: list[str] = []


# --- Order ----------------------------------------------------------------


class Order(BaseModel):
    order_id: str
    mandate_id: str
    state: OrderState
    merchant_id: str
    checkout_id: str
    checkout_jwt: str
    checkout: CheckoutClaims
    total: float
    decision: Decision | None = None
    checkout_mandate_jwt: str | None = None
    payment_mandate_jwt: str | None = None
    pay_id: str | None = None
    approval_url: str | None = None
    tbc_status: str | None = None
    result_code: str | None = None
    confirmed_amount: float | None = None
    receipts: list[str] = []  # payment receipts signed by the adapter
    merchant_order_id: str | None = None
    payment_created_at: datetime | None = None
    held_at: datetime | None = None
    delivered_at: datetime | None = None
    inspection_attempts: int = 0
    complaint_count: int = 0  # new complaint = inspection started from HELD
    verdict: Verdict | None = None
    pending_offer: float | None = None  # offered capture amount (minor defect)
    fraud_signals: list[str] = []
    warning: str | None = None  # completion/cancel failed: flag in the human console
    history: list[dict] = []
    created_at: datetime
    updated_at: datetime
