"""ყველა კონტრაქტი ერთ ადგილას. 0:30-ზე იყინება; ცვლილება მხოლოდ ორივე პროგრამისტის თანხმობით."""
from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, Field


class OrderState(str, Enum):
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
    """ღია მანდატის შეზღუდვები (ჩვენი სქემა; AP2 v0.2 ამას გაფართოების წერტილად ტოვებს)."""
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
    jwt: Optional[str] = None          # მომხმარებლის ხელმოწერით, დადასტურების შემდეგ
    status: Literal["draft", "active", "closed"] = "draft"
    created_at: datetime


class CheckoutItem(BaseModel):
    product_id: str
    name: str
    category: str
    qty: int = 1
    unit_price: float
    old_price: Optional[float] = None


class CheckoutClaims(BaseModel):
    """მაღაზიის ხელმოწერილი Checkout JWT-ის შიგთავსი."""
    checkout_id: str
    merchant_id: str
    items: list[CheckoutItem]
    total: float
    currency: str = "GEL"
    delivery_by: date
    reservation_id: str
    promo_id: Optional[str] = None


# --- Policy ----------------------------------------------------------------

Outcome = Literal["ALLOW", "NEEDS_APPROVAL", "DENY"]


class RuleResult(BaseModel):
    code: str                      # P1..P10
    ok: bool
    on_fail: Outcome
    reason_ka: str = ""


class Decision(BaseModel):
    outcome: Outcome
    failed_rules: list[str]
    reasons_ka: list[str]          # მომხმარებლისთვის, ქართულად
    rules: list[RuleResult] = []


# --- Inspector ----------------------------------------------------------------

class Verdict(BaseModel):
    product_match: Literal["match", "mismatch", "cannot_tell"]
    damage: Literal["none", "minor", "major", "cannot_tell"]
    evidence_quality: Literal["clear", "unclear"]
    confidence: float = Field(ge=0, le=1)
    findings_ka: list[str] = []
    missing_evidence_ka: list[str] = []


SettlementKind = Literal["capture_full", "capture_partial", "release", "human_review",
                         "offer_discount", "ask_more_evidence"]


class SettlementAction(BaseModel):
    kind: SettlementKind
    amount: Optional[float] = None       # capture_partial / offer_discount-ისთვის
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
    decision: Optional[Decision] = None
    checkout_mandate_jwt: Optional[str] = None
    payment_mandate_jwt: Optional[str] = None
    pay_id: Optional[str] = None
    approval_url: Optional[str] = None
    tbc_status: Optional[str] = None
    result_code: Optional[str] = None
    confirmed_amount: Optional[float] = None
    receipts: list[str] = []             # ადაპტერის ხელმოწერილი Payment Receipt-ები
    merchant_order_id: Optional[str] = None
    payment_created_at: Optional[datetime] = None
    held_at: Optional[datetime] = None
    delivered_at: Optional[datetime] = None
    inspection_attempts: int = 0
    complaint_count: int = 0                 # ახალი საჩივარი = HELD-იდან ინსპექციის დაწყება
    verdict: Optional[Verdict] = None
    pending_offer: Optional[float] = None    # შეთავაზებული ჩამოსაჭრელი თანხა (minor)
    fraud_signals: list[str] = []
    warning: Optional[str] = None            # completion/cancel ჩავარდა: ნიშანი ადამიანის კონსოლში
    history: list[dict] = []
    created_at: datetime
    updated_at: datetime
