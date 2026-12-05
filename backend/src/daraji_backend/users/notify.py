"""Order state changes and operator actions -> in-app notifications for the owning user.

Called by the orchestrator after a state change is committed (Daraji._move). It never raises: a lost
notification must never undo or block a state change. A failure is logged and written to the audit
(`notify_failed`, error type only). Anonymous orders (no owner) produce nothing.
Only the `in_app` channel is delivered; `email` is stored as a preference (no email provider yet).
"""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from daraji_backend.contracts import OrderState as S
from daraji_backend.users.repo import UsersRepo

log = logging.getLogger("daraji.notify")

Text = dict[str, str]  # {"ka": ..., "en": ...}

# new state -> (kind, title, body). {order} is filled with the order id.
_STATE_MESSAGES: dict[S, tuple[str, Text, Text]] = {
    S.APPROVAL_PENDING: (
        "approval_needed",
        {"ka": "შეკვეთას შენი დადასტურება სჭირდება", "en": "Your order needs your approval"},
        {
            "ka": "შეკვეთა {order} ლიმიტს სცდება ან წესი ვერ გაიარა: გადახედე და დაადასტურე.",
            "en": "Order {order} is over a limit or failed a rule: review and approve it.",
        },
    ),
    S.HELD: (
        "order_update",
        {"ka": "თანხა დაბლოკილია", "en": "Payment is on hold"},
        {
            "ka": "შეკვეთის {order} თანხა დაბლოკილია და გადაირიცხება მხოლოდ მიწოდების შემოწმების შემდეგ.",
            "en": "The money for order {order} is held and is paid out only after the delivery check.",
        },
    ),
    S.HUMAN_REVIEW: (
        "inspection_result",
        {"ka": "შეკვეთა ოპერატორთან გადავიდა", "en": "Your order went to a human reviewer"},
        {
            "ka": "შეკვეთის {order} ფოტოს შემოწმებამ ცალსახა პასუხი ვერ მისცა: ოპერატორი გადაწყვეტს.",
            "en": "The photo check for order {order} was not conclusive: an operator will decide.",
        },
    ),
    S.CAPTURED: (
        "order_update",
        {"ka": "გადახდა დასრულდა", "en": "Payment completed"},
        {"ka": "შეკვეთის {order} თანხა მაღაზიას გადაეცა.", "en": "The money for order {order} was paid to the shop."},
    ),
    S.PARTIAL_CAPTURED: (
        "order_update",
        {"ka": "გადახდა ფასდაკლებით დასრულდა", "en": "Payment completed with a discount"},
        {
            "ka": "შეკვეთაზე {order} მაღაზიას შემცირებული თანხა გადაეცა, დანარჩენი დაგიბრუნდა.",
            "en": "A reduced amount for order {order} was paid to the shop; the rest returned to you.",
        },
    ),
    S.RELEASED: (
        "order_update",
        {"ka": "თანხა დაგიბრუნდა", "en": "Money released"},
        {
            "ka": "შეკვეთის {order} დაბლოკილი თანხა გათავისუფლდა.",
            "en": "The held money for order {order} was released.",
        },
    ),
}
# a result reached from INSPECTING is the outcome of the photo inspection
_INSPECTION_RESULT_STATES = {S.CAPTURED, S.PARTIAL_CAPTURED, S.RELEASED}

DISPUTE_UPDATE = (
    {"ka": "დავის სტატუსი შეიცვალა", "en": "Your claim was updated"},
    {"ka": "დავა შეკვეთაზე {order}: ახალი სტატუსი {status}.", "en": "Claim on order {order}: new status {status}."},
)
SUPPORT_REPLY = (
    {"ka": "მხარდაჭერამ გიპასუხა", "en": "Support replied"},
    {"ka": "ახალი პასუხი მიმართვაზე „{subject}“.", "en": 'New reply on your ticket "{subject}".'},
)


def _fill(text: Text, **kw: Any) -> Text:
    """Constant message templates; the values are data (str.format does not evaluate them)."""
    return {lang: t.format(**kw) for lang, t in text.items()}


def _safe_audit(service: Any, order_id: str | None, detail: dict) -> None:
    try:
        service.audit.append(order_id, "orchestrator", "notify_failed", detail)
    except Exception:  # noqa: BLE001 - nothing else to do; the log line already exists
        log.warning("notify_failed audit entry could not be written")


def _repo(service: Any) -> UsersRepo | None:
    db = getattr(service, "db", None)
    return UsersRepo(db) if db is not None and hasattr(db, "conn") and hasattr(db, "lock") else None


def order_state_changed(service: Any, order_id: str, old: S, new: S) -> None:
    """Notify the owner of `order_id` about old -> new. Never raises."""
    msg = _STATE_MESSAGES.get(new)
    if msg is None:
        return
    kind, title, body = msg
    if new in _INSPECTION_RESULT_STATES and old == S.INSPECTING:
        kind = "inspection_result"
    try:
        repo = _repo(service)
        if repo is None:  # test doubles without a database
            return
        repo.notify_order_owner(order_id, kind, title, _fill(body, order=order_id), f"/orders/{order_id}")
    except Exception as exc:  # noqa: BLE001 - a notification must never break a state change
        log.warning("order notification failed: %s", type(exc).__name__)
        _safe_audit(service, order_id, {"kind": kind, "to": new.value, "error": type(exc).__name__})


def dispute_updated(service: Any, user_id: UUID, order_id: str, status: str) -> None:
    title, body = DISPUTE_UPDATE
    try:
        repo = _repo(service)
        if repo is not None:
            repo.notify_user(
                user_id, "dispute_update", title, _fill(body, order=order_id, status=status), order_id, "/disputes"
            )
    except Exception as exc:  # noqa: BLE001
        log.warning("dispute notification failed: %s", type(exc).__name__)
        _safe_audit(service, order_id, {"kind": "dispute_update", "error": type(exc).__name__})


def support_replied(service: Any, user_id: UUID, ticket_id: UUID, subject: str) -> None:
    title, body = SUPPORT_REPLY
    try:
        repo = _repo(service)
        if repo is not None:
            repo.notify_user(
                user_id, "support_reply", title, _fill(body, subject=subject[:80]), None, f"/support/{ticket_id}"
            )
    except Exception as exc:  # noqa: BLE001
        log.warning("support notification failed: %s", type(exc).__name__)
        _safe_audit(service, None, {"kind": "support_reply", "error": type(exc).__name__})
