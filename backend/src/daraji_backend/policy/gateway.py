"""Policy gateway: ერთადერთი კომპონენტი, რომელსაც გადახდის ადაპტერთან წვდომა აქვს.

აგენტი იძახებს request_purchase(checkout_id)-ს; დანარჩენს აქ ვწყვეტთ. მდგომარეობას აქ არ ვცვლით:
gateway აბრუნებს შედეგს, orchestrator კი მას მდგომარეობად აქცევს.
"""
from __future__ import annotations

from datetime import date
from typing import Awaitable, Callable, Optional

from daraji_backend.ap2 import mandates
from daraji_backend.audit.log import AuditLog
from daraji_backend.contracts import CheckoutClaims, Decision, OpenMandate, Order
from daraji_backend.payments.tbc import Payment, TbcClient, TbcError
from daraji_backend.policy import injection, rules

MerchantCall = Callable[[str, str, dict], Awaitable[dict]]   # (merchant_id, tool, args) -> dict


class PolicyGateway:
    def __init__(self, tbc: TbcClient, audit: AuditLog, merchant_call: MerchantCall, public_base_url: str,
                 classifier: Optional[injection.Classifier] = None, expiration_minutes: int = 12):
        self._tbc = tbc
        self.audit = audit
        self.merchant_call = merchant_call
        self.public_base_url = public_base_url.rstrip("/")
        self.classifier = classifier
        self.expiration_minutes = expiration_minutes
        self.blocked_merchants: set[str] = set()

    # --- ყიდვამდე -------------------------------------------------------------

    async def evaluate(self, mandate: OpenMandate, checkout_jwt: str, has_active_payment: bool,
                       order_id: str) -> tuple[Decision, Optional[CheckoutClaims]]:
        """P1–P10. ხელმოწერის შემოწმებამდე checkout-ის შიგთავსს არ ვენდობით."""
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

        ev = rules.Evidence(signature_ok=sig_ok, signature_error=sig_err, reservation_active=reservation_active,
                            promo_terms=promo, injection_hits=hits, active_payment_exists=has_active_payment,
                            price_history=rules.price_history(merchant_id, item.product_id), today=date.today())
        decision = rules.evaluate_purchase(mandate.terms, claims, ev)
        if "P8" in decision.failed_rules:
            self.blocked_merchants.add(merchant_id)
        for rr in decision.rules:
            if not rr.ok:
                self.audit.append(order_id, "policy", "rule_failed",
                                  {"rule": rr.code, "on_fail": rr.on_fail, "reason": rr.reason_ka})
        self.audit.append(order_id, "policy", "decision",
                          {"outcome": decision.outcome, "failed_rules": decision.failed_rules,
                           "total": claims.total, "merchant": merchant_id, "injection_hits": hits})
        return decision, claims

    # --- ბლოკი ---------------------------------------------------------------

    async def create_hold(self, order: Order, mandate: OpenMandate) -> Payment:
        """ALLOW (ან ადამიანის თანხმობა) → AP2 დახურული მანდატები → TBC preAuth."""
        order.checkout_mandate_jwt = mandates.sign_checkout_mandate(order.checkout_jwt, mandate.jwt or "")
        order.payment_mandate_jwt = mandates.sign_payment_mandate(order.checkout_jwt, order.total,
                                                                   order.checkout.currency, order.merchant_id)
        try:
            payment = await self._tbc.create_payment(
                order_id=order.order_id, amount=order.total, currency=order.checkout.currency,
                extra=mandates.extra_field(order.checkout_jwt),
                return_url=f"{self.public_base_url}/ui/return?order={order.order_id}",
                callback_url=f"{self.public_base_url}/payments/tbc/callback",
                expiration_minutes=self.expiration_minutes)
        except TbcError as exc:
            self.audit.append(order.order_id, "payments", "tbc_create_error",
                              {"http": exc.http_status, "problem": exc.problem})
            raise
        order.pay_id = payment.pay_id
        order.approval_url = payment.approval_url
        order.tbc_status = payment.status
        self._receipt(order, payment.status, order.total, "create")
        self.audit.append(order.order_id, "payments", "tbc_create",
                          {"payId": payment.pay_id, "status": payment.status, "amount": order.total,
                           "preAuth": True})
        return payment

    async def sync_payment(self, order: Order, source: str) -> Payment:
        """callback-ის შინაარსს არ ვენდობით: სტატუსს ყოველთვის GET-ით ვკითხულობთ."""
        payment = await self._tbc.get_payment(order.pay_id or "")
        changed = payment.status != order.tbc_status
        order.tbc_status = payment.status
        order.result_code = payment.result_code
        if payment.confirmed_amount:
            order.confirmed_amount = payment.confirmed_amount
        self.audit.append(order.order_id, "payments", f"tbc_{source}",
                          {"payId": order.pay_id, "status": payment.status, "resultCode": payment.result_code,
                           "changed": changed})
        if changed and payment.status in ("WaitingConfirm", "Failed", "Expired"):
            self._receipt(order, payment.status, payment.amount, "status", payment.result_code)
        return payment

    # --- ანგარიშსწორება ------------------------------------------------------

    async def capture(self, order: Order, amount: float, actor: str) -> Payment:
        if amount <= 0 or amount > order.total + 1e-9:
            raise ValueError(f"completion amount {amount} must be in (0, {order.total}]")
        try:
            payment = await self._tbc.complete(order.pay_id or "", amount)
        except TbcError as exc:
            self.audit.append(order.order_id, "payments", "tbc_completion_error",
                              {"http": exc.http_status, "problem": exc.problem, "amount": amount, "by": actor})
            raise
        order.tbc_status = payment.status or "Succeeded"
        order.confirmed_amount = payment.confirmed_amount or amount
        self._receipt(order, order.tbc_status, amount, "completion")
        self.audit.append(order.order_id, "payments", "tbc_completion",
                          {"payId": order.pay_id, "amount": amount, "returned": round(order.total - amount, 2),
                           "status": order.tbc_status, "by": actor})
        return payment

    async def release(self, order: Order, actor: str) -> None:
        try:
            await self._tbc.cancel(order.pay_id or "")
        except TbcError as exc:
            self.audit.append(order.order_id, "payments", "tbc_cancel_error",
                              {"http": exc.http_status, "problem": exc.problem, "by": actor})
            raise
        # დოკუმენტაცია არ ამბობს, რომელი სტატუსი ბრუნდება: 200-ს ვენდობით და მერე სტატუსს ვლოგავთ.
        try:
            status = (await self._tbc.get_payment(order.pay_id or "")).status
        except TbcError:
            status = "unknown"
        order.tbc_status = status
        self._receipt(order, status, 0.0, "cancel")
        self.audit.append(order.order_id, "payments", "tbc_cancel",
                          {"payId": order.pay_id, "status_after": status, "by": actor})

    async def refund_partial(self, order: Order, refund: float, actor: str) -> None:
        """მხოლოდ მაშინ, როცა sandbox-ში preAuth არ მუშაობს და თანხა უკვე ჩამოჭრილია."""
        try:
            await self._tbc.cancel(order.pay_id or "", refund)
        except TbcError as exc:
            self.audit.append(order.order_id, "payments", "tbc_refund_error",
                              {"http": exc.http_status, "problem": exc.problem, "by": actor})
            raise
        order.confirmed_amount = round(order.total - refund, 2)
        self._receipt(order, "PartialReturned", refund, "refund")
        self.audit.append(order.order_id, "payments", "tbc_refund", {"payId": order.pay_id, "refund": refund, "by": actor})

    def _receipt(self, order: Order, status: str, amount: Optional[float], action: str,
                 result_code: Optional[str] = None) -> None:
        reference = mandates.sha256_hex(order.payment_mandate_jwt or order.checkout_jwt)
        order.receipts.append(mandates.sign_receipt(reference, order.pay_id, status, amount, action, result_code))
