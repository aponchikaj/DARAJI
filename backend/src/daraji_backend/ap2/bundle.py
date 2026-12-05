"""Evidence bundle for a dispute: one JSON plus verify_bundle(bundle)."""

from __future__ import annotations

from daraji_backend.ap2 import mandates
from daraji_backend.contracts import OpenMandate, Order


def build_bundle(order: Order, mandate: OpenMandate | None, photos: list[dict], audit: list[dict]) -> dict:
    return {
        "order_id": order.order_id,
        "state": order.state.value,
        "pay_id": order.pay_id,
        "open_mandate": mandate.jwt if mandate else None,
        "checkout_jwt": order.checkout_jwt,
        "checkout_mandate": order.checkout_mandate_jwt,
        "payment_mandate": order.payment_mandate_jwt,
        "receipts": order.receipts,
        "photos_sha256": [p["sha256"] for p in photos],
        "inspector_verdict": order.verdict.model_dump() if order.verdict else None,
        "fraud_signals": order.fraud_signals,
        "audit": audit,
        "amounts": {
            "authorized": order.total,
            "pending_offer": order.pending_offer,
            "confirmed": order.confirmed_amount,
            "returned": None if order.confirmed_amount is None else round(order.total - order.confirmed_amount, 2),
        },
    }


MONEY_STATES = {"PAYMENT_CREATED", "HELD", "INSPECTING", "HUMAN_REVIEW", "CAPTURED", "PARTIAL_CAPTURED", "RELEASED"}


def verify_bundle(bundle: dict) -> dict:
    """Re-verify every signature and check that the hashes link up."""
    problems: list[str] = []
    warnings: list[str] = []

    def check(token: str | None, signer: str, label: str) -> dict | None:
        if not token:
            problems.append(f"{label}: missing")
            return None
        try:
            claims = mandates.verify(token, signer, verify_exp=False)
            if not claims.get("jti"):
                warnings.append(f"{label}: no jti (legacy token, replay protection not applicable)")
            return claims
        except mandates.SignatureError as exc:
            problems.append(f"{label}: {exc}")
            return None

    om = check(bundle.get("open_mandate"), "user", "open_mandate")
    co_jwt = bundle.get("checkout_jwt")
    unverified = mandates.jwt.decode(co_jwt, options={"verify_signature": False}) if co_jwt else {}
    co = check(co_jwt, unverified.get("merchant_id", ""), "checkout_jwt")
    chash = mandates.checkout_hash(co_jwt) if co_jwt else None

    # once money moved (or receipts exist), both closed mandates are mandatory
    money_moved = bool(bundle.get("receipts")) or bundle.get("state") in MONEY_STATES
    if money_moved:
        for key in ("checkout_mandate", "payment_mandate"):
            if not bundle.get(key):
                problems.append(f"{key}: missing although a payment exists")

    if bundle.get("checkout_mandate"):
        cm = check(bundle["checkout_mandate"], "agent", "checkout_mandate")
        if cm and cm.get("checkout_hash") != chash:
            problems.append("checkout_mandate: checkout_hash mismatch")
        if cm and om and cm.get("open_mandate_hash") != mandates.sha256_hex(bundle["open_mandate"]):
            problems.append("checkout_mandate: open_mandate_hash mismatch")
    pm = None
    if bundle.get("payment_mandate"):
        pm = check(bundle["payment_mandate"], "agent", "payment_mandate")
        if pm and pm.get("checkout_hash") != chash:
            problems.append("payment_mandate: checkout_hash mismatch")
        if pm and co and abs(pm.get("amount", 0) - co.get("total", -1)) > 0.001:
            problems.append("payment_mandate: amount differs from signed checkout")
        if pm and co and pm.get("payee") != co.get("merchant_id"):
            problems.append("payment_mandate: payee differs from checkout merchant")
    if om and co and co.get("total", 0) > om.get("max_amount", 0):
        problems.append("checkout total exceeds open mandate max_amount")

    ref = mandates.sha256_hex(bundle["payment_mandate"]) if bundle.get("payment_mandate") else None
    for i, r in enumerate(bundle.get("receipts") or []):
        claims = check(r, "payments", f"receipt[{i}]")
        if not claims:
            continue
        if ref is None or claims.get("reference") != ref:
            problems.append(f"receipt[{i}]: not tied to this order's payment mandate")
        if bundle.get("pay_id") and claims.get("tbc_pay_id") != bundle["pay_id"]:
            problems.append(f"receipt[{i}]: TBC payId differs from this order's payment")

    prev = None
    for e in bundle.get("audit") or []:
        # the bundle holds only this order's entries, so only their order is checked
        if prev and e["seq"] <= prev:
            problems.append("audit: entries out of order")
        prev = e["seq"]
    result: dict = {"ok": not problems, "problems": problems}
    if warnings:  # key only present when something is flagged, keeps the existing response shape
        result["warnings"] = warnings
    return result
