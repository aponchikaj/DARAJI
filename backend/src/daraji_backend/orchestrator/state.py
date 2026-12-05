"""შეკვეთის მდგომარეობების მანქანა. მდგომარეობას მხოლოდ orchestrator ცვლის."""
from __future__ import annotations

from datetime import datetime, timezone

from daraji_backend.contracts import Order, OrderState as S

TRANSITIONS: dict[S, set[S]] = {
    S.MANDATE_SET: {S.CHECKOUT_READY},
    S.CHECKOUT_READY: {S.APPROVAL_PENDING, S.PAYMENT_CREATED, S.DENIED},
    S.APPROVAL_PENDING: {S.PAYMENT_CREATED, S.DENIED},
    S.PAYMENT_CREATED: {S.HELD, S.PAYMENT_FAILED},
    # HELD → CAPTURED / RELEASED: ორი ტაიმერი და „ყველაფერი რიგზეა" ღილაკი
    S.HELD: {S.INSPECTING, S.CAPTURED, S.RELEASED},
    S.INSPECTING: {S.CAPTURED, S.PARTIAL_CAPTURED, S.RELEASED, S.HUMAN_REVIEW},
    S.HUMAN_REVIEW: {S.CAPTURED, S.PARTIAL_CAPTURED, S.RELEASED},
    S.PAYMENT_FAILED: {S.CHECKOUT_READY},
    S.DENIED: {S.MANDATE_SET},
    S.CAPTURED: set(),
    S.PARTIAL_CAPTURED: set(),
    S.RELEASED: set(),
}


class InvalidTransition(Exception):
    pass


def now() -> datetime:
    return datetime.now(timezone.utc)


def transition(order: Order, new: S, reason: str = "") -> None:
    if new not in TRANSITIONS[order.state]:
        raise InvalidTransition(f"{order.order_id}: {order.state.value} → {new.value} is not allowed")
    order.history.append({"from": order.state.value, "to": new.value, "at": now().isoformat(), "reason": reason})
    order.state = new
    order.updated_at = now()
