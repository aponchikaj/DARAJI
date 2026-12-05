"""Policy gateway: the only component with access to the payment adapter.

The agent calls request_purchase(checkout_id); the rest is decided here. State is not changed here:
the gateway returns a result and the orchestrator turns it into a state.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

import pydantic

from daraji_backend import config
from daraji_backend.agent import usage
from daraji_backend.ap2 import mandates
from daraji_backend.audit.log import AuditLog
from daraji_backend.contracts import CheckoutClaims, Decision, MandateTerms, OpenMandate, Order
from daraji_backend.payments.tbc import Payment, TbcClient, TbcError
from daraji_backend.policy import injection, rules
from daraji_backend.util.clock import today_tbilisi

MerchantCall = Callable[[str, str, dict], Awaitable[dict]]  # (merchant_id, tool, args) -> dict


class PaymentsDisabled(TbcError):
    """Kill switch on (or a refused payment mandate): no TBC call was made. A TbcError so callers deny the order."""

    def __init__(self, detail: str):
        super().__init__(403, {"title": "payments disabled", "detail": detail})


class MalformedCheckout(ValueError):
    """The checkout token is not a JWT or its payload is not a checkout: no order can be built from it."""


def _dict(value: Any) -> dict:
    """Merchant answers are untrusted: anything that is not an object counts as an empty answer."""
    return value if isinstance(value, dict) else {}


def open_mandate_problem(mandate: OpenMandate) -> str:
    """ "" when the user's signed open mandate is valid, names this mandate and carries exactly its terms.

    The rules read mandate.terms from the database; binding them to the signed JWT means a changed row
    (limit, categories, deadline) cannot widen what the user signed.
    """
    try:
        claims = mandates.verify(mandate.jwt or "", "user", require=("exp",))
    except (mandates.SignatureError, FileNotFoundError, ValueError) as exc:
        return str(exc)
    if claims.get("type") != "open_mandate" or claims.get("mandate_id") != mandate.mandate_id:
        return "open mandate: type or mandate_id differs"
    try:
        signed = MandateTerms.model_validate({k: claims[k] for k in MandateTerms.model_fields if k in claims})
    except pydantic.ValidationError:
        return "open mandate: signed terms unreadable"
    if signed != mandate.terms:
        return "open mandate: stored terms differ from the signed ones"
    return ""


class PolicyGateway:
    def __init__(
        self,
        tbc: TbcClient,
        audit: AuditLog,
        merchant_call: MerchantCall,
        public_base_url: str,
        classifier: injection.Classifier | None = None,
        expiration_minutes: int = 12,
        settings: Any | None = None,
    ):
        self.settings = settings if settings is not None else config.settings
        self._tbc = tbc
        self.audit = audit
        self.merchant_call = merchant_call
        self.public_base_url = public_base_url.rstrip("/")
        self.classifier = classifier
        self.expiration_minutes = expiration_minutes
        self.blocked_merchants: set[str] = set()

    # --- before purchase ---------------------------------------------------------

    def payments_enabled(self, override: bool | None = None) -> bool:
        return override if override is not None else bool(self.settings.PAYMENTS_ENABLED)

    async def evaluate(
        self,
        mandate: OpenMandate,
        checkout_jwt: str,
        has_active_payment: bool,
        order_id: str,
        *,
        payments_enabled: bool | None = None,
        spent_last_hour: float = 0.0,
        spent_last_day: float = 0.0,
        max_spend_per_hour: float | None = None,
        max_spend_per_day: float | None = None,
        intent_keywords: frozenset[str] | None = None,
        cheapest_matching_price: float | None = None,
    ) -> tuple[Decision, CheckoutClaims | None]:
        """K1, P1-P10, V1, P12. The checkout payload is not trusted before its signature is checked.

        Spend sums, the request's intent keywords and the cheapest matching alternative come from the
        orchestrator (it owns the orders and the merchant search); caps default to the settings.
        """
        enabled = self.payments_enabled(payments_enabled)
        if not enabled:
            self.audit.append(order_id, "policy", "kill_switch", {"payments_enabled": False, "where": "evaluate"})
        claims = self.parse_checkout(checkout_jwt, order_id)
        merchant_id = claims.merchant_id
        sig_ok, sig_err = True, ""
        try:
            mandates.verify_checkout(checkout_jwt)
        except (mandates.SignatureError, FileNotFoundError, ValueError) as exc:
            sig_ok, sig_err = False, str(exc)
        if sig_ok and (problem := open_mandate_problem(mandate)):
            sig_ok, sig_err = False, problem
        # an empty checkout is denied by P1; the lookups below still need a line to ask about
        item = claims.items[0] if claims.items else None
        pid = item.product_id if item else ""

        # independent merchant reads, concurrently (they used to be three sequential MCP round trips)
        async def promo_terms() -> dict | None:
            if not claims.promo_id:
                return None
            res = _dict(await self.merchant_call(merchant_id, "get_promo_terms", {"promo_id": claims.promo_id}))
            return res if res.get("ok") else None

        res, product, promo = await asyncio.gather(
            self.merchant_call(merchant_id, "reservation_status", {"reservation_id": claims.reservation_id}),
            self.merchant_call(merchant_id, "get_product", {"product_id": pid}),
            promo_terms(),
        )
        res, product = _dict(res), _dict(product)
        reservation_active = bool(item) and res.get("active") is True and res.get("product_id") == pid

        texts = [product.get("description"), (promo or {}).get("text")]
        hits: list[str] = []
        with usage.llm_context(order_id=order_id, purpose="classifier"):  # cost per order (llm_calls)
            for result in await asyncio.gather(*(injection.scan_with_classifier(t, self.classifier) for t in texts)):
                hits += result.hits
        # typed fields reach the agent and the UI too: a dirty name/model/color/category blocks the merchant
        hits += injection.typed_hits(product)
        for it in claims.items:
            hits += [f"checkout_{h}" for h in injection.typed_hits({"name": it.name, "category": it.category})]
        if merchant_id in self.blocked_merchants:
            hits.append("merchant_blocked_in_session")

        ev = rules.Evidence(
            signature_ok=sig_ok,
            signature_error=sig_err,
            reservation_active=reservation_active,
            promo_terms=promo,
            injection_hits=hits,
            active_payment_exists=has_active_payment,
            price_history=rules.price_history(merchant_id, pid),
            today=today_tbilisi(),
            payments_enabled=enabled,
            spent_last_hour=spent_last_hour,
            spent_last_day=spent_last_day,
            max_spend_per_hour=max_spend_per_hour
            if max_spend_per_hour is not None
            else self.settings.MAX_SPEND_PER_HOUR,
            max_spend_per_day=max_spend_per_day if max_spend_per_day is not None else self.settings.MAX_SPEND_PER_DAY,
            intent_keywords=intent_keywords or None,
            # typed fields only (name, model, color, tags, category); the checkout line covers a failed lookup
            item_keywords=rules.item_keywords(product if product.get("ok") is not False else {})
            | rules.item_keywords({"name": item.name, "category": item.category} if item else {}),
            cheapest_matching_price=cheapest_matching_price,
            intent_price_tolerance_pct=float(
                getattr(self.settings, "INTENT_PRICE_TOLERANCE_PCT", rules.INTENT_PRICE_TOLERANCE_PCT)
            ),
        )
        decision = rules.evaluate_purchase(mandate.terms, claims, ev)
        if "P8" in decision.failed_rules:
            self.blocked_merchants.add(merchant_id)
        for rr in decision.rules:
            if not rr.ok:
                self.audit.append(
                    order_id, "policy", "rule_failed", {"rule": rr.code, "on_fail": rr.on_fail, "reason": rr.reason_ka}
                )
        self.audit.append(
            order_id,
            "policy",
            "decision",
            {
                "outcome": decision.outcome,
                "failed_rules": decision.failed_rules,
                "total": claims.total,
                "merchant": merchant_id,
                "injection_hits": hits,
                "signature_error": sig_err,
                "payments_enabled": enabled,
                "spent_last_hour": spent_last_hour,
                "spent_last_day": spent_last_day,
                "intent_keywords": sorted(intent_keywords or ()),
                "cheapest_matching_price": cheapest_matching_price,
            },
        )
        return decision, claims

    def parse_checkout(self, checkout_jwt: str, order_id: str) -> CheckoutClaims:
        """Decode (unverified) and type the checkout; P4 checks the signature. Garbage -> MalformedCheckout."""
        try:
            unverified = mandates.jwt.decode(checkout_jwt, options={"verify_signature": False})
            return CheckoutClaims.model_validate(unverified)
        except (mandates.jwt.PyJWTError, pydantic.ValidationError) as exc:
            self.audit.append(
                order_id,
                "policy",
                "checkout_malformed",
                {"error": type(exc).__name__, "checkout_hash": mandates.checkout_hash(checkout_jwt)},
            )
            raise MalformedCheckout(type(exc).__name__) from exc

    # --- hold --------------------------------------------------------------------

    async def create_hold(self, order: Order, mandate: OpenMandate, *, payments_enabled: bool | None = None) -> Payment:
        """ALLOW (or human approval) -> closed AP2 mandates -> TBC preAuth.

        Defence in depth: the kill switch is checked again here, before any mandate or TBC call.
        """
        if not self.payments_enabled(payments_enabled):
            self.audit.append(
                order.order_id, "policy", "kill_switch", {"payments_enabled": False, "where": "create_hold"}
            )
            raise PaymentsDisabled(rules.KILL_SWITCH_REASON_KA)
        if order.pay_id:  # one order, one TBC payment: a second hold would authorize the money twice
            self.audit.append(order.order_id, "policy", "hold_refused", {"reason": "order already has a payment"})
            raise PaymentsDisabled("order already has a payment")
        human_present = order.decision is not None and order.decision.outcome == "NEEDS_APPROVAL"
        mode = "human_present" if human_present else "human_not_present"
        order.checkout_mandate_jwt = mandates.sign_checkout_mandate(order.checkout_jwt, mandate.jwt or "")
        order.payment_mandate_jwt = mandates.sign_payment_mandate(
            order.checkout_jwt,
            order.total,
            order.checkout.currency,
            order.merchant_id,
            human_present=human_present,
        )
        try:  # a payment mandate is spent once (jti); a replay never reaches TBC
            mandates.consume_payment_mandate(order.payment_mandate_jwt)
        except mandates.SignatureError as exc:
            self.audit.append(order.order_id, "policy", "payment_mandate_refused", {"error": str(exc), "mode": mode})
            raise PaymentsDisabled(f"payment mandate refused: {exc}") from exc
        try:
            payment = await self._tbc.create_payment(
                order_id=order.order_id,
                amount=order.total,
                currency=order.checkout.currency,
                extra=mandates.extra_field(order.checkout_jwt),
                return_url=f"{self.public_base_url}/ui/return?order={order.order_id}",
                callback_url=f"{self.public_base_url}/payments/tbc/callback",
                expiration_minutes=self.expiration_minutes,
            )
        except TbcError as exc:
            self.audit.append(
                order.order_id, "payments", "tbc_create_error", {"http": exc.http_status, "problem": exc.problem}
            )
            raise
        order.pay_id = payment.pay_id
        order.approval_url = payment.approval_url
        order.tbc_status = payment.status
        self._receipt(order, payment.status, order.total, "create")
        self.audit.append(
            order.order_id,
            "payments",
            "tbc_create",
            {
                "payId": payment.pay_id,
                "status": payment.status,
                "amount": order.total,
                "preAuth": True,
                "mandate_mode": mode,
            },
        )
        return payment

    async def sync_payment(self, order: Order, source: str) -> Payment:
        """Never trust the callback body: always read the status with GET."""
        payment = await self._tbc.get_payment(order.pay_id or "")
        changed = payment.status != order.tbc_status
        order.tbc_status = payment.status
        order.result_code = payment.result_code
        if payment.confirmed_amount:
            order.confirmed_amount = payment.confirmed_amount
        if changed or source != "poll":  # a poll that sees nothing new writes nothing
            self.audit.append(
                order.order_id,
                "payments",
                f"tbc_{source}",
                {
                    "payId": order.pay_id,
                    "status": payment.status,
                    "resultCode": payment.result_code,
                    "changed": changed,
                },
            )
        if changed and payment.status in ("WaitingConfirm", "Failed", "Expired"):
            self._receipt(order, payment.status, payment.amount, "status", payment.result_code)
        return payment

    # --- settlement --------------------------------------------------------------

    async def capture(self, order: Order, amount: float, actor: str) -> Payment:
        if amount <= 0 or amount > order.total + 1e-9:
            raise ValueError(f"completion amount {amount} must be in (0, {order.total}]")
        try:
            payment = await self._tbc.complete(order.pay_id or "", amount)
        except TbcError as exc:
            self.audit.append(
                order.order_id,
                "payments",
                "tbc_completion_error",
                {"http": exc.http_status, "problem": exc.problem, "amount": amount, "by": actor},
            )
            raise
        order.tbc_status = payment.status or "Succeeded"
        order.confirmed_amount = payment.confirmed_amount or amount
        self._receipt(order, order.tbc_status, amount, "completion")
        self.audit.append(
            order.order_id,
            "payments",
            "tbc_completion",
            {
                "payId": order.pay_id,
                "amount": amount,
                "returned": round(order.total - amount, 2),
                "status": order.tbc_status,
                "by": actor,
            },
        )
        return payment

    async def release(self, order: Order, actor: str) -> None:
        try:
            await self._tbc.cancel(order.pay_id or "")
        except TbcError as exc:
            self.audit.append(
                order.order_id,
                "payments",
                "tbc_cancel_error",
                {"http": exc.http_status, "problem": exc.problem, "by": actor},
            )
            raise
        # the docs do not say which status follows: trust the 200, then log the status
        try:
            status = (await self._tbc.get_payment(order.pay_id or "")).status
        except TbcError:
            status = "unknown"
        order.tbc_status = status
        self._receipt(order, status, 0.0, "cancel")
        self.audit.append(
            order.order_id, "payments", "tbc_cancel", {"payId": order.pay_id, "status_after": status, "by": actor}
        )

    async def refund_partial(self, order: Order, refund: float, actor: str) -> None:
        """Only when preAuth does not work in the sandbox and the amount was already captured."""
        try:
            await self._tbc.cancel(order.pay_id or "", refund)
        except TbcError as exc:
            self.audit.append(
                order.order_id,
                "payments",
                "tbc_refund_error",
                {"http": exc.http_status, "problem": exc.problem, "by": actor},
            )
            raise
        self.record_refund(order, refund, actor)

    def record_reconciled(self, order: Order, status: str, amount: float, action: str, actor: str) -> None:
        """A capture whose answer was lost but whose result the status re-read proved: receipt + audit."""
        self._receipt(order, status, amount, f"{action}_reconciled")
        self.audit.append(
            order.order_id,
            "payments",
            "tbc_reconciled",
            {"payId": order.pay_id, "action": action, "status": status, "amount": amount, "by": actor},
        )

    def record_refund(self, order: Order, refund: float, actor: str) -> None:
        """Receipt + audit for a partial refund TBC made (answered, or found later by reconcile)."""
        order.confirmed_amount = round(order.total - refund, 2)
        self._receipt(order, "PartialReturned", refund, "refund")
        self.audit.append(
            order.order_id, "payments", "tbc_refund", {"payId": order.pay_id, "refund": refund, "by": actor}
        )

    def _receipt(
        self, order: Order, status: str, amount: float | None, action: str, result_code: str | None = None
    ) -> None:
        reference = mandates.sha256_hex(order.payment_mandate_jwt or order.checkout_jwt)
        order.receipts.append(mandates.sign_receipt(reference, order.pay_id, status, amount, action, result_code))
