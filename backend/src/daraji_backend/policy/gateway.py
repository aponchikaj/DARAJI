"""Policy gateway: the only component with access to the payment adapter.

The agent calls request_purchase(checkout_id); the rest is decided here. State is not changed here:
the gateway returns a result and the orchestrator turns it into a state.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import date

from daraji_backend.ap2 import mandates
from daraji_backend.audit.log import AuditLog
from daraji_backend.contracts import CheckoutClaims, Decision, OpenMandate, Order
from daraji_backend.payments.tbc import Payment, TbcClient, TbcError
from daraji_backend.policy import injection, rules

MerchantCall = Callable[[str, str, dict], Awaitable[dict]]  # (merchant_id, tool, args) -> dict


class PolicyGateway:
    def __init__(
        self,
        tbc: TbcClient,
        audit: AuditLog,
        merchant_call: MerchantCall,
        public_base_url: str,
        classifier: injection.Classifier | None = None,
        expiration_minutes: int = 12,
    ):
        self._tbc = tbc
        self.audit = audit
        self.merchant_call = merchant_call
        self.public_base_url = public_base_url.rstrip("/")
        self.classifier = classifier
        self.expiration_minutes = expiration_minutes
        self.blocked_merchants: set[str] = set()

    # --- before purchase ---------------------------------------------------------

    async def evaluate(
        self, mandate: OpenMandate, checkout_jwt: str, has_active_payment: bool, order_id: str
    ) -> tuple[Decision, CheckoutClaims | None]:
        """P1-P10. The checkout payload is not trusted before its signature is checked."""
        unverified = mandates.jwt.decode(checkout_jwt, options={"verify_signature": False})
        merchant_id = unverified.get("merchant_id", "")
        sig_ok, sig_err = True, ""
        try:
            mandates.verify(checkout_jwt, merchant_id)
            mandates.verify(mandate.jwt or "", "user")
        except (mandates.SignatureError, FileNotFoundError, ValueError) as exc:
            sig_ok, sig_err = False, str(exc)
        claims = CheckoutClaims.model_validate(unverified)
        item = claims.items[0]

        res = await self.merchant_call(merchant_id, "reservation_status", {"reservation_id": claims.reservation_id})
        reservation_active = bool(res.get("active")) and res.get("product_id") == item.product_id

        product = await self.merchant_call(merchant_id, "get_product", {"product_id": item.product_id})
        promo = None
        if claims.promo_id:
            promo_res = await self.merchant_call(merchant_id, "get_promo_terms", {"promo_id": claims.promo_id})
            promo = promo_res if promo_res.get("ok") else None
        texts = [product.get("description"), (promo or {}).get("text")]
        hits: list[str] = []
        for t in texts:
            hits += (await injection.scan_with_classifier(t, self.classifier)).hits
        if merchant_id in self.blocked_merchants:
            hits.append("merchant_blocked_in_session")

        ev = rules.Evidence(
            signature_ok=sig_ok,
            signature_error=sig_err,
            reservation_active=reservation_active,
            promo_terms=promo,
            injection_hits=hits,
            active_payment_exists=has_active_payment,
            price_history=rules.price_history(merchant_id, item.product_id),
            today=date.today(),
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
            },
        )
        return decision, claims

    # --- hold --------------------------------------------------------------------

    async def create_hold(self, order: Order, mandate: OpenMandate) -> Payment:
        """ALLOW (or human approval) -> closed AP2 mandates -> TBC preAuth."""
        order.checkout_mandate_jwt = mandates.sign_checkout_mandate(order.checkout_jwt, mandate.jwt or "")
        order.payment_mandate_jwt = mandates.sign_payment_mandate(
            order.checkout_jwt, order.total, order.checkout.currency, order.merchant_id
        )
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
            {"payId": payment.pay_id, "status": payment.status, "amount": order.total, "preAuth": True},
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
