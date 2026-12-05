"""Orchestrator business logic. The API (orchestrator/app.py) and agent tools only call this class.

Every money action goes through PolicyGateway; here we only handle states, timers and ordering.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

from daraji_backend.agent import usage
from daraji_backend.ap2 import mandates
from daraji_backend.ap2.bundle import build_bundle
from daraji_backend.audit.log import checkpoint_now, head_snapshot, maybe_checkpoint
from daraji_backend.config import Settings
from daraji_backend.contracts import MandateTerms, OpenMandate, Order, SettlementAction, Verdict
from daraji_backend.contracts import OrderState as S
from daraji_backend.orchestrator import photos as photo_checks
from daraji_backend.orchestrator import state
from daraji_backend.orchestrator.db import DB
from daraji_backend.orchestrator.merchant_client import MerchantClient
from daraji_backend.orchestrator.photos import PhotoStore, make_photo_store
from daraji_backend.payments.tbc import Payment, TbcError
from daraji_backend.policy import injection, rules, settlement
from daraji_backend.policy.gateway import MalformedCheckout, PolicyGateway, open_mandate_problem
from daraji_backend.users import notify


def active_schema_file(s: Settings) -> Path:
    return Path(s.PHOTO_DIR).parent / "active_schema"


def save_active_schema(s: Settings, schema: str) -> None:
    path = active_schema_file(s)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(schema, encoding="utf-8")


def load_active_schema(s: Settings) -> str:
    """The schema the last demo reset switched to, so a restart (or `fastapi dev` reload) stays on it."""
    path = active_schema_file(s)
    if s.DEMO_RESET_ENABLED and path.exists():
        name = path.read_text(encoding="utf-8").strip()
        if name.startswith(f"{s.DB_SCHEMA}_r"):
            return name
    return s.DB_SCHEMA


ACTIVE_PAYMENT_STATES = {S.PAYMENT_CREATED, S.HELD, S.INSPECTING, S.HUMAN_REVIEW}
# V1 velocity: money a payment was created for and not released (held or captured), across all mandates
SPEND_STATES = ACTIVE_PAYMENT_STATES | {S.CAPTURED, S.PARTIAL_CAPTURED}
TIMER_RETRY_MAX_S = 3600.0  # a timer capture/release TBC refused is retried with doubling waits up to this
MERCHANT_NAMES = {"merchant_a": "მაღაზია A", "merchant_b": "მაღაზია B", "merchant_c": "მაღაზია C"}
HONEST_DISCOUNT_GAP_PTS = rules.DISCOUNT_TOLERANCE_PTS


log = logging.getLogger(__name__)


class InvalidVerdict(Exception):
    pass


class Inspector(Protocol):
    async def inspect(self, order: Order, photos: list[tuple[bytes, str]]) -> Verdict: ...


class ServiceError(Exception):
    def __init__(self, message_ka: str, status: int = 400):
        super().__init__(message_ka)
        self.message_ka = message_ka
        self.status = status


class Daraji:
    def __init__(
        self,
        db: DB,
        gateway: PolicyGateway,
        merchants: dict[str, MerchantClient],
        inspector: Inspector | None,
        settings: Settings,
        clock: Callable[[], datetime] = state.now,
        photo_store: PhotoStore | None = None,
    ):
        self.db = db
        self.audit = db.audit
        self.gateway = gateway
        self.merchants = merchants
        self.inspector = inspector
        self.s = settings
        self.clock = clock
        self.photo_store = photo_store or make_photo_store(settings)
        self._lock = asyncio.Lock()
        self._tick_errors: set[tuple[str, str]] = set()
        self._timer_retry: dict[str, tuple[int, datetime]] = {}  # order_id -> (failed timer runs, next try)

    async def merchant_call(self, merchant_id: str, tool: str, args: dict[str, Any]) -> dict:
        client = self.merchants.get(merchant_id)
        if not client:
            return {"ok": False, "error": f"UNKNOWN_MERCHANT {merchant_id}"}
        return await client.call(tool, args)

    def _order(self, order_id: str) -> Order:
        order = self.db.get_order(order_id)
        if not order:
            raise ServiceError(f"შეკვეთა {order_id} ვერ მოიძებნა", 404)
        return order

    def _move(self, order: Order, new: S, actor: str, reason: str = "") -> None:
        old = order.state
        state.transition(order, new, reason)
        with self.db.transaction():
            self.db.save_order(order)
            self.audit.append(order.order_id, actor, "state", {"from": old.value, "to": new.value, "reason": reason})
        # after the commit; never raises (a lost notification must not undo or block the state change)
        notify.order_state_changed(self, order.order_id, old, new)

    # =================================================================== mandate

    def propose_mandate(self, terms: MandateTerms) -> OpenMandate:
        """The agent drafts the mandate; the user signs it with confirm_mandate (UI)."""
        m = OpenMandate(
            mandate_id=f"MND-{self.db.next_id('mandate')}", terms=terms, status="draft", created_at=self.clock()
        )
        self.db.save_mandate(m)
        self.audit.append(
            None, "shopper", "mandate_proposed", {"mandate_id": m.mandate_id, **terms.model_dump(mode="json")}
        )
        return m

    def confirm_mandate(self, mandate_id: str, terms: MandateTerms | None = None) -> OpenMandate:
        m = self.db.get_mandate(mandate_id)
        if not m or m.status != "draft":
            raise ServiceError("მანდატი ვერ მოიძებნა ან უკვე დადასტურებულია", 404)
        if terms:  # the user may adjust the numbers in the UI
            m.terms = terms
        deadline_end = datetime.combine(m.terms.deadline, datetime.max.time(), tzinfo=self.clock().tzinfo)
        exp_seconds = max(int((deadline_end - self.clock()).total_seconds()), 3600)
        m.jwt = mandates.sign_open_mandate(m.mandate_id, m.terms.model_dump(mode="json"), exp_seconds)
        m.status = "active"
        self.db.save_mandate(m)
        self.audit.append(
            None, "human", "mandate_signed", {"mandate_id": m.mandate_id, "hash": mandates.sha256_hex(m.jwt)}
        )
        return m

    # =================================================================== purchase

    def _checkout_in_use(self, checkout_jwt: str) -> Order | None:
        """An order that already used this checkout (same token, or same merchant + checkout_id).

        One signed checkout reserves one unit: it may back one payment only, whatever the mandate.
        Denied and failed orders free the checkout (their reservation is released or expired).
        """
        try:
            claims = mandates.jwt.decode(checkout_jwt, options={"verify_signature": False})
        except Exception:  # noqa: BLE001 - malformed tokens are rejected by P4 in the gateway
            return None
        merchant_id, checkout_id = claims.get("merchant_id"), claims.get("checkout_id")
        if not (isinstance(merchant_id, str) and isinstance(checkout_id, str)):
            # an order is only created from readable claims (str merchant_id/checkout_id), so neither its key
            # nor its token can match this one
            return None
        # same token implies same (merchant_id, checkout_id): one indexed lookup covers both cases
        return self.db.checkout_in_use(merchant_id, checkout_id)

    async def request_purchase(self, mandate_id: str, checkout_jwt: str) -> Order:
        """The agent's only "money" tool. The Policy engine decides."""
        async with self._lock:
            mandate = self.db.get_mandate(mandate_id)
            if not mandate or mandate.status != "active":
                raise ServiceError("აქტიური, ხელმოწერილი მანდატი არ არის. ჯერ დაადასტურე მანდატი.")
            siblings = self.db.list_orders(mandate_id=mandate_id)
            if any(o.state in (S.CHECKOUT_READY, S.APPROVAL_PENDING) for o in siblings):
                raise ServiceError("ამ მანდატზე წინა checkout ჯერ გადაწყვეტილებას ელოდება (AP2: ერთი აქტიური checkout)")
            has_active_payment = any(o.state in ACTIVE_PAYMENT_STATES for o in siblings)
            if used := self._checkout_in_use(checkout_jwt):
                self.audit.append(
                    used.order_id,
                    "policy",
                    "checkout_replay",
                    {"mandate_id": mandate_id, "checkout_hash": mandates.checkout_hash(checkout_jwt)},
                )
                raise ServiceError(
                    f"ეს checkout უკვე გამოყენებულია შეკვეთაში {used.order_id}: ერთ checkout-ზე მხოლოდ ერთი გადახდა"
                )

            order_id = f"ORD-{self.db.next_id('order')}"
            self.audit.append(
                order_id,
                "shopper",
                "request_purchase",
                {"mandate_id": mandate_id, "checkout_hash": mandates.checkout_hash(checkout_jwt)},
            )
            spent_hour, spent_day = self._recent_spend()
            intent = rules.intent_keywords(mandate.terms.description_ka)
            cheapest = await self._cheapest_matching_price(mandate, intent, checkout_jwt, order_id)
            try:
                decision, claims = await self.gateway.evaluate(
                    mandate,
                    checkout_jwt,
                    has_active_payment,
                    order_id,
                    payments_enabled=self.s.PAYMENTS_ENABLED,
                    spent_last_hour=spent_hour,
                    spent_last_day=spent_day,
                    max_spend_per_hour=self.s.MAX_SPEND_PER_HOUR,
                    max_spend_per_day=self.s.MAX_SPEND_PER_DAY,
                    intent_keywords=intent or None,
                    cheapest_matching_price=cheapest,
                )
            except MalformedCheckout as exc:  # audited by the gateway; no order exists without readable claims
                raise ServiceError("checkout ტოკენი არავალიდურია: შეკვეთა ვერ შეიქმნება") from exc
            now = self.clock()
            order = Order(
                order_id=order_id,
                mandate_id=mandate_id,
                state=S.MANDATE_SET,
                merchant_id=claims.merchant_id,
                checkout_id=claims.checkout_id,
                checkout_jwt=checkout_jwt,
                checkout=claims,
                total=claims.total,
                decision=decision,
                created_at=now,
                updated_at=now,
            )
            self._move(order, S.CHECKOUT_READY, "policy", "signed checkout received")

            if decision.outcome == "DENY":
                self._move(order, S.DENIED, "policy", ", ".join(decision.failed_rules))
                await self._release_reservation(order)
            elif decision.outcome == "NEEDS_APPROVAL":
                self._move(order, S.APPROVAL_PENDING, "policy", ", ".join(decision.failed_rules))
            else:
                await self._create_hold(order, mandate)
            return order

    async def _cheapest_matching_price(
        self, mandate: OpenMandate, intent: frozenset[str], checkout_jwt: str, order_id: str
    ) -> float | None:
        """P12 input: the lowest price among in-mandate items that carry every specific intent keyword.

        Only when the request names a model (P12 compares prices only then). Candidates: both merchants'
        typed data via compare_products (blocked merchants and quarantined names already out), in a mandate
        category, claimed in stock, no proven fake discount; only items cheaper than this checkout are read.
        A failed lookup gives None (no price evidence) and an audit entry: it never blocks or approves.
        """
        want = rules.specific(intent)
        if not any(k.startswith("m:") for k in want):
            return None
        try:
            claims = mandates.jwt.decode(checkout_jwt, options={"verify_signature": False})
            total = float(claims.get("total") or 0)
            found = await self.compare_products("", mandate.terms.max_amount)
            candidates = []
            for it in found["items"]:  # sorted by price
                if total and it["price"] >= total:
                    break
                if it.get("category") not in mandate.terms.categories:
                    continue
                if it.get("in_stock_claimed") is False or it.get("discount_honest") is False:
                    continue
                candidates.append(it)
            # one concurrent round of reads instead of one MCP round trip per cheaper item (held under the lock)
            products = await asyncio.gather(
                *(
                    self.merchant_call(it["merchant_id"], "get_product", {"product_id": it["product_id"]})
                    for it in candidates
                )
            )
            for it, product in zip(candidates, products, strict=True):  # still cheapest first
                if not isinstance(product, dict) or product.get("ok") is False:
                    continue
                if want <= rules.item_keywords(product):
                    return float(it["price"])
        except Exception as exc:  # noqa: BLE001 - lookup is advisory; the rule passes without it
            self.audit.append(order_id, "policy", "intent_lookup_failed", {"error": type(exc).__name__})
        return None

    def _recent_spend(self) -> tuple[float, float]:
        """V1 input: order totals with a payment created in the last hour and the last 24 hours, all mandates."""
        return self.db.recent_spend(self.clock())  # orders.spend_at window sums in SQL (schema step 130)

    async def _create_hold(self, order: Order, mandate: OpenMandate) -> None:
        try:
            await self.gateway.create_hold(order, mandate, payments_enabled=self.s.PAYMENTS_ENABLED)
        except TbcError as exc:
            # Never leave the order in CHECKOUT_READY/APPROVAL_PENDING: that would block the mandate for good.
            order.warning = f"TBC create: {exc}"
            self._move(order, S.DENIED, "payments", "TBC payment could not be created")
            await self._release_reservation(order)
            raise ServiceError(f"გადახდის შექმნა ვერ მოხერხდა: {exc.problem.get('detail') or exc}", 502) from exc
        order.payment_created_at = self.clock()
        self._move(order, S.PAYMENT_CREATED, "policy", "preAuth payment created")

    async def human_approve(self, order_id: str) -> Order:
        async with self._lock:
            order = self._order(order_id)
            if order.state != S.APPROVAL_PENDING:
                raise ServiceError(f"შეკვეთა {order.state.value} მდგომარეობაშია, დასადასტურებელი არაფერია")
            mandate = self.db.get_mandate(order.mandate_id)
            self.audit.append(order_id, "human", "human_approve", {"total": order.total})
            res = await self.merchant_call(
                order.merchant_id, "reservation_status", {"reservation_id": order.checkout.reservation_id}
            )
            item = order.checkout.items[0] if order.checkout.items else None
            if (
                not isinstance(res, dict)
                or res.get("active") is not True
                or res.get("product_id") != getattr(item, "product_id", None)
            ):
                self._move(order, S.DENIED, "policy", "reservation expired while waiting for approval")
                raise ServiceError("დაჯავშნის ვადა გავიდა დადასტურების ლოდინში. აგენტი ხელახლა დაჯავშნის.")
            # A human may waive NEEDS_APPROVAL rules only. DENY rules that can change while the order waited are
            # checked again: the mandate (closed, expired, terms changed), the checkout (expired) and V1 (other
            # mandates may have spent in the meantime). K1 is re-checked in create_hold.
            if failed := self._approval_recheck(order, mandate):
                for code, detail in failed:
                    self.audit.append(
                        order_id,
                        "policy",
                        "rule_failed",
                        {"rule": code, "on_fail": "DENY", "at": "approve", "detail": detail},
                    )
                self._move(order, S.DENIED, "policy", ", ".join(c for c, _ in failed) + " at approval")
                await self._release_reservation(order)
                raise ServiceError(
                    "დადასტურების დროს პოლიტიკის წესი დაირღვა ("
                    + ", ".join(c for c, _ in failed)
                    + "): შეკვეთა უარყოფილია"
                )
            await self._create_hold(order, mandate)
            return order

    def _approval_recheck(self, order: Order, mandate: OpenMandate | None) -> list[tuple[str, str]]:
        """[(rule, detail)] of DENY rules that no longer hold for an order waiting in APPROVAL_PENDING."""
        failed: list[tuple[str, str]] = []
        if mandate is None or mandate.status != "active":
            failed.append(("P4", "mandate missing or not active"))
        elif problem := open_mandate_problem(mandate):
            failed.append(("P4", problem))
        try:
            mandates.verify_checkout(order.checkout_jwt)
        except (mandates.SignatureError, FileNotFoundError, ValueError) as exc:
            failed.append(("P4", f"checkout: {exc}"))
        hour, day = self._recent_spend()
        ok, _ = rules._velocity_ok(
            order.total,
            rules.Evidence(
                signature_ok=True,
                today=self.clock().date(),
                spent_last_hour=hour,
                spent_last_day=day,
                max_spend_per_hour=self.s.MAX_SPEND_PER_HOUR,
                max_spend_per_day=self.s.MAX_SPEND_PER_DAY,
            ),
        )
        if not ok:
            failed.append(("V1", f"spent hour={hour} day={day} + {order.total}"))
        return failed

    async def human_deny(self, order_id: str) -> Order:
        async with self._lock:
            order = self._order(order_id)
            if order.state != S.APPROVAL_PENDING:
                raise ServiceError(f"შეკვეთა {order.state.value} მდგომარეობაშია")
            self.audit.append(order_id, "human", "human_deny", {})
            self._move(order, S.DENIED, "human", "user declined")
            await self._release_reservation(order)
            return order

    async def _release_reservation(self, order: Order) -> None:
        await self.merchant_call(
            order.merchant_id, "release_reservation", {"reservation_id": order.checkout.reservation_id}
        )

    # =================================================================== payment status

    async def on_callback(self, pay_id: str) -> Order | None:
        order = self.db.get_order_by_pay_id(pay_id)
        if not order:
            self.audit.append(None, "payments", "tbc_callback_unknown", {"payId": pay_id})
            return None
        return await self.refresh_payment(order.order_id, "callback")

    async def refresh_payment(self, order_id: str, source: str = "poll") -> Order:
        """Idempotent: a second callback does not change the state, but it is logged."""
        async with self._lock:
            order = self._order(order_id)
            if order.state != S.PAYMENT_CREATED:
                self.audit.append(order_id, "payments", f"tbc_{source}_ignored", {"state": order.state.value})
                return order
            payment = await self.gateway.sync_payment(order, source)
            if payment.status in ("WaitingConfirm", "Succeeded"):
                if payment.status == "Succeeded":
                    order.warning = "preAuth არ მუშაობს: თანხა ჩამოიჭრა, ანგარიშსწორება refund-ით"
                order.held_at = self.clock()
                self._move(order, S.HELD, "payments", f"TBC {payment.status}")
                await self._confirm_merchant_order(order)
            elif payment.status in ("Failed", "Expired"):
                self._move(
                    order, S.PAYMENT_FAILED, "payments", f"TBC {payment.status} {payment.result_code or ''}".strip()
                )
                await self._release_reservation(order)
            else:
                self.db.save_order(order)
            return order

    async def _confirm_merchant_order(self, order: Order) -> None:
        """Create the merchant order after the hold. On failure keep a warning; tick() retries (lock held)."""
        receipt = order.receipts[-1] if order.receipts else ""
        res = await self.merchant_call(
            order.merchant_id, "confirm_order", {"checkout_id": order.checkout_id, "payment_receipt": receipt}
        )
        if res.get("ok") and res.get("order_id"):
            order.merchant_order_id = res["order_id"]
            if order.warning and order.warning.startswith("merchant confirm_order"):
                order.warning = None
            with self.db.transaction():
                self.db.save_order(order)
                self.audit.append(order.order_id, order.merchant_id, "order_confirmed", res)
            return
        warning = f"merchant confirm_order failed: {res.get('error')}"
        if order.warning != warning:  # one audit row per distinct failure, not one per tick
            order.warning = warning
            self.audit.append(order.order_id, order.merchant_id, "order_confirm_failed", res)
        self.db.save_order(order)

    # =================================================================== delivery

    async def sync_delivery(self, order: Order) -> None:
        if order.delivered_at or not order.merchant_order_id:
            return
        res = await self.merchant_call(order.merchant_id, "get_order_status", {"order_id": order.merchant_order_id})
        if res.get("status") == "delivered":
            order.delivered_at = self.clock()
            with self.db.transaction():
                self.db.save_order(order)
                self.audit.append(order.order_id, order.merchant_id, "delivered", res)

    async def demo_deliver(self, order_id: str, damaged: bool = False) -> Order:
        async with self._lock:
            order = self._order(order_id)
            if order.state != S.HELD or not order.merchant_order_id:
                raise ServiceError("ჩაბარება შესაძლებელია მხოლოდ დაბლოკილ შეკვეთაზე")
            await self.merchant_call(
                order.merchant_id,
                "demo_set_status",
                {"order_id": order.merchant_order_id, "status": "delivered", "damaged": damaged},
            )
            await self.sync_delivery(order)
            return order

    # =================================================================== after delivery

    async def confirm_ok(self, order_id: str) -> Order:
        async with self._lock:
            order = self._order(order_id)
            if order.state != S.HELD or not order.delivered_at:
                raise ServiceError("დადასტურება შესაძლებელია ჩაბარებული, დაბლოკილი შეკვეთისთვის")
            self.audit.append(order_id, "human", "user_confirmed_ok", {})
            await self._execute(
                order, SettlementAction(kind="capture_full", reasons_ka=["მყიდველმა დაადასტურა"]), "human"
            )
            return order

    async def submit_photos(self, order_id: str, photos: list[tuple[bytes, str]], complaint: str = "") -> dict:
        """photos: [(bytes, media_type)]. Three code checks run before the verdict, without the LLM."""
        async with self._lock:
            order = self._order(order_id)
            if order.state not in (S.HELD, S.INSPECTING) or order.pending_offer is not None:
                raise ServiceError(f"ფოტოს ატვირთვა {order.state.value} მდგომარეობაში შეუძლებელია")
            if not photos:
                raise ServiceError("ფოტო არ არის ატვირთული")
            signals = []
            if not order.delivered_at:
                signals.append("order_not_delivered")
            if order.state == S.HELD:  # a new complaint (not an extra photo for the same one)
                order.complaint_count += 1
                if order.complaint_count > 1:
                    signals.append("repeat_complaint")
            stored = []  # files first: the store may be a network call, which must not sit inside a transaction
            hashes, exif_notes = [], []  # AI-59 perceptual hashes, AI-61 EXIF soft notes (audit only)
            earlier = self.db.other_phashes(order_id)
            catalog = await asyncio.to_thread(photo_checks.catalog_phashes)
            checked = []  # photos with their real media type: what the Inspector receives
            analyzed = []
            for data, media_type in photos:
                # hashing/decoding an 8 MB image and the store (Cloudinary = blocking HTTP) run in a worker
                # thread: on the event loop they would stall every request, callback and SSE stream meanwhile
                analyzed.append(
                    (
                        data,
                        media_type,
                        *await asyncio.to_thread(photo_checks.analyze, data, order.delivered_at, self.clock()),
                    )
                )
            holders = self.db.photo_orders_many([a[2] for a in analyzed])  # one query for every photo's sha256
            for data, media_type, digest, sniffed, ph, note in analyzed:
                media_type = sniffed or media_type  # the bytes decide, not the client's Content-Type
                checked.append((data, media_type))
                others = [o for o in holders.get(digest, []) if o != order_id]
                if others:
                    signals.append(f"duplicate_photo:{others[0]}")
                if ph:  # None for undecodable bytes (demo marker files): no signal
                    hashes.append((digest, ph))
                    near = [o for o, h in earlier if photo_checks.hamming(ph, h) <= photo_checks.PHASH_MAX_DISTANCE]
                    if near and near[0] not in others:
                        signals.append(f"phash_duplicate:{near[0]}")
                    reused = [
                        p for p, h in catalog.items() if photo_checks.hamming(ph, h) <= photo_checks.PHASH_MAX_DISTANCE
                    ]
                    if reused:
                        signals.append(f"catalog_photo_reuse:{reused[0]}")
                if note:
                    exif_notes.append({"sha256": digest} | note)
                ext = {"image/png": "png", "image/webp": "webp"}.get(media_type, "jpg")
                stored.append((digest, await asyncio.to_thread(self.photo_store.save, order_id, digest, ext, data)))
            order.fraud_signals = sorted(set(order.fraud_signals + signals))
            order.inspection_attempts += 1
            with self.db.transaction():  # photo rows + state change + audit entry: one commit, one round trip
                phashes = dict(hashes)
                for digest, path in stored:  # the perceptual hash goes in the same INSERT (AI-59)
                    self.db.add_photo(order_id, digest, path, self.clock().isoformat(), phash=phashes.get(digest))
                if order.state == S.HELD:
                    self._move(order, S.INSPECTING, "human", complaint or "photo uploaded")
                self.audit.append(
                    order_id,
                    "human",
                    "photos_uploaded",
                    {
                        "count": len(photos),
                        "attempt": order.inspection_attempts,
                        "complaint": complaint,
                        "fraud_signals": signals,
                        "sha256": [digest for digest, _ in stored],
                    },
                )
                for note in exif_notes:  # soft hint for the human reviewer: never a fraud signal
                    self.audit.append(order_id, "orchestrator", "photo_exif_note", note)

            verdict = await self._inspect(order, checked)
            if verdict is None:
                action = SettlementAction(
                    kind="human_review", reasons_ka=["Inspector-მა ორჯერ არავალიდური პასუხი დააბრუნა"]
                )
            else:
                action = settlement.decide(
                    verdict,
                    total=order.total,
                    auto_refund_limit=self._mandate_terms(order).auto_refund_limit,
                    attempt=order.inspection_attempts,
                    fraud_signals=order.fraud_signals,
                    minor_discount_pct=self.s.PARTIAL_CAPTURE_DISCOUNT_PERCENT,
                    min_confidence=self.s.INSPECTOR_MIN_CONFIDENCE,
                )
            self.audit.append(order_id, "policy", "settlement_decision", action.model_dump())
            await self._execute(order, action, "policy")
            return {"order": order, "verdict": verdict, "action": action}

    async def _inspect(self, order: Order, photos: list[tuple[bytes, str]]) -> Verdict | None:
        if not self.inspector:
            raise ServiceError("Inspector არ არის კონფიგურირებული", 503)
        if getattr(self.inspector, "limit_of", False) is None:  # AI-62: second opinion above this mandate limit
            self.inspector.limit_of = lambda o: self._mandate_terms(o).auto_approve_limit
        for attempt in (1, 2):  # one retry, then HUMAN_REVIEW
            try:
                with usage.llm_context(order_id=order.order_id, purpose="inspector"):  # AI-49 llm_calls rows
                    verdict = await self.inspector.inspect(order, photos)
            except Exception as exc:  # noqa: BLE001 - any Inspector failure: retry once, then a human (never stuck)
                error = str(exc) if isinstance(exc, InvalidVerdict) else f"{type(exc).__name__}: {exc}"[:300]
                self.audit.append(order.order_id, "inspector", "verdict_invalid", {"attempt": attempt, "error": error})
                continue
            order.verdict = verdict
            flags = getattr(self.inspector, "last_meta", {}).get("flags") or []  # AI-60: e.g. photo_text_instruction
            if flags:  # a fraud signal: settlement sends the order to a human
                order.fraud_signals = sorted(set(order.fraud_signals + flags))
            with self.db.transaction():
                self.db.save_order(order)
                self.audit.append(
                    order.order_id,
                    "inspector",
                    "verdict",
                    verdict.model_dump() | getattr(self.inspector, "last_meta", {}),
                )
            return verdict
        return None

    def _mandate_terms(self, order: Order) -> MandateTerms:
        return self.db.get_mandate(order.mandate_id).terms

    async def answer_offer(self, order_id: str, accept: bool) -> Order:
        async with self._lock:
            order = self._order(order_id)
            if order.pending_offer is None or order.state != S.INSPECTING:
                raise ServiceError("ფასდაკლების შეთავაზება არ არის")
            amount = order.pending_offer
            self.audit.append(order_id, "human", "offer_answer", {"accept": accept, "amount": amount})
            if accept:
                await self._execute(order, SettlementAction(kind="capture_partial", amount=amount), "human")
            else:
                order.pending_offer = None
                self._move(order, S.HUMAN_REVIEW, "human", "discount declined")
            return order

    async def human_decision(self, order_id: str, action: str, amount: float | None = None) -> Order:
        """Human console: full capture, partial capture (with amount), release."""
        async with self._lock:
            order = self._order(order_id)
            if order.state != S.HUMAN_REVIEW:
                raise ServiceError("ეს შეკვეთა ადამიანის განხილვაზე არ არის")
            kinds = {"capture_full": "capture_full", "capture_partial": "capture_partial", "release": "release"}
            if action not in kinds:
                raise ServiceError("action: capture_full | capture_partial | release")
            if action == "capture_partial" and amount is not None:
                amount = round(amount, 2)  # TBC amounts are in tetri; never send (or record) a third decimal
            if action == "capture_partial" and (amount is None or not 0 < amount < order.total):
                raise ServiceError(f"ნაწილობრივი თანხა უნდა იყოს 0-სა და {order.total:.2f}-ს შორის")
            self.audit.append(order_id, "human", "human_decision", {"action": action, "amount": amount})
            await self._execute(order, SettlementAction(kind=kinds[action], amount=amount), "human")
            return order

    _TARGET = {
        "capture_full": S.CAPTURED,
        "capture_partial": S.PARTIAL_CAPTURED,
        "release": S.RELEASED,
        "human_review": S.HUMAN_REVIEW,
    }

    async def _execute(self, order: Order, action: SettlementAction, actor: str) -> None:
        """Policy decision -> TBC -> state. Callers hold self._lock and pass a freshly read order.

        The target state is checked before any money moves. On a TBC 4xx/5xx the state does not change;
        on a network error the status is re-read so a capture/cancel that did go through is not lost.
        """
        target = self._TARGET.get(action.kind)
        if target is not None and target not in state.TRANSITIONS[order.state]:
            raise ServiceError(f"{action.kind} შეუძლებელია {order.state.value} მდგომარეობიდან", 409)
        captured_already = order.tbc_status == "Succeeded"  # sandbox without preAuth
        try:
            if action.kind == "capture_full":
                if not captured_already:
                    await self.gateway.capture(order, order.total, actor)
                order.pending_offer = None
                self._move(order, S.CAPTURED, actor, "; ".join(action.reasons_ka))
            elif action.kind == "capture_partial":
                if captured_already and not self._charged_up_front(order):
                    # Succeeded without a preAuth-less hold: a completion whose answer (and amount) was lost.
                    # A refund now would take the discount twice; a human checks TBC instead.
                    order.warning = (
                        "TBC: Succeeded, მაგრამ დაჭერა preAuth იყო; დასრულებული თანხა უცნობია. "
                        "ხელახალი ჩამოჭრა/დაბრუნება შეჩერდა, შეამოწმე TBC-ში"
                    )
                    self.db.save_order(order)
                    raise ServiceError(order.warning, 409)
                if captured_already:
                    # an earlier refund whose answer was lost may already be done: look before refunding again
                    payment = await self.gateway.sync_payment(order, "pre_refund")
                    if self._refund_found(order, payment, action, actor):
                        return
                    if payment.status != "Succeeded" or (payment.returned_amount or 0) > 0:
                        # TBC already refunded something else: a second refund could double it. A human decides.
                        order.warning = (
                            f"TBC-ზე უკვე დაბრუნებულია {payment.returned_amount or 0:.2f} ₾ ({payment.status}); "
                            "ხელახალი დაბრუნება შეჩერდა, შეამოწმე TBC-ში"
                        )
                        self.db.save_order(order)
                        raise ServiceError(order.warning, 409)
                    await self.gateway.refund_partial(order, round(order.total - action.amount, 2), actor)
                else:
                    await self.gateway.capture(order, action.amount, actor)
                order.pending_offer = None
                self._move(order, S.PARTIAL_CAPTURED, actor, f"captured {action.amount:.2f}")
            elif action.kind == "release":
                await self.gateway.release(order, actor)
                order.pending_offer = None  # an offer cannot outlive the hold it was about
                self._move(order, S.RELEASED, actor, "; ".join(action.reasons_ka))
            elif action.kind == "human_review":
                self._move(order, S.HUMAN_REVIEW, actor, "; ".join(action.reasons_ka))
            elif action.kind == "offer_discount":
                order.pending_offer = action.amount
                self.db.save_order(order)
            elif action.kind == "ask_more_evidence":
                self.db.save_order(order)
        except TbcError as exc:
            if exc.http_status == 0 and action.kind in ("capture_full", "capture_partial", "release"):
                if await self._reconcile(order, action, actor, captured_already):
                    return
                if order.warning and "უცნობია" in order.warning:  # outcome unknown: keep that exact warning
                    raise ServiceError(order.warning, 502) from exc
            order.warning = f"{action.kind} ჩავარდა: {exc}"
            self.db.save_order(order)
            raise ServiceError(f"TBC-მ მოქმედება უარყო ({exc.http_status}); მდგომარეობა არ შეცვლილა", 502) from exc

    @staticmethod
    def _charged_up_front(order: Order) -> bool:
        """Sandbox without preAuth: the hold itself came back Succeeded (money taken at once, refund to settle)."""
        return any(h.get("to") == S.HELD.value and h.get("reason") == "TBC Succeeded" for h in order.history)

    def _refund_found(self, order: Order, payment: Payment, action: SettlementAction, actor: str) -> bool:
        """No preAuth: TBC already shows this order's discount refund -> record it and settle. True if settled."""
        refund = round(order.total - action.amount, 2)
        if payment.status != "PartialReturned" or abs((payment.returned_amount or 0) - refund) >= 0.005:
            return False
        self.gateway.record_refund(order, refund, actor)
        order.pending_offer = None
        self._move(order, S.PARTIAL_CAPTURED, actor, f"captured {action.amount:.2f} (refund found at TBC)")
        return True

    async def _reconcile(self, order: Order, action: SettlementAction, actor: str, captured_already: bool) -> bool:
        """After a network error: did the capture/cancel happen anyway? True if the state was settled."""
        try:
            payment = await self.gateway.sync_payment(order, "reconcile")
        except TbcError:
            order.warning = f"{action.kind}: კავშირი გაწყდა, შედეგი უცნობია. შეამოწმე TBC-ის სტატუსი"
            self.db.save_order(order)
            return False
        if action.kind == "capture_partial" and captured_already:
            # no preAuth: the money was taken up front and the discount is a refund. "Succeeded" means the
            # refund did NOT happen (keep the state so it can be retried); PartialReturned means it did.
            return self._refund_found(order, payment, action, actor)
        if action.kind in ("capture_full", "capture_partial") and payment.status == "Succeeded":
            if payment.confirmed_amount is None:
                # TBC says Succeeded but not how much: never guess full vs partial
                order.warning = f"{action.kind}: კავშირი გაწყდა; TBC: Succeeded, თანხა უცნობია. შეამოწმე TBC-ის სტატუსი"
                self.db.save_order(order)
                return False
            kept = round(payment.confirmed_amount, 2)
            expected = order.total if action.kind == "capture_full" else round(action.amount, 2)
            order.confirmed_amount = kept
            order.pending_offer = None
            if abs(kept - expected) >= 0.005:
                # the money moved, but not as this action asked: record what TBC kept and flag it for a human
                order.warning = f"{action.kind}: TBC-მ ჩამოჭრა {kept:.2f} ₾, მოსალოდნელი იყო {expected:.2f} ₾. შეამოწმე"
                self.audit.append(
                    order.order_id,
                    "payments",
                    "tbc_amount_mismatch",
                    {"payId": order.pay_id, "action": action.kind, "kept": kept, "expected": expected},
                )
            self.gateway.record_reconciled(order, payment.status, kept, action.kind, actor)
            full = kept >= order.total - 0.001
            self._move(
                order,
                S.CAPTURED if full else S.PARTIAL_CAPTURED,
                actor,
                f"settled {kept:.2f} (reconciled after network error)",
            )
            return True
        if action.kind == "release" and payment.status in ("Returned", "Cancelled", "Canceled", "Expired"):
            order.pending_offer = None
            self._move(order, S.RELEASED, actor, "released (reconciled after network error)")
            return True
        return False

    # =================================================================== timers

    async def tick(self) -> None:
        """Background loop (every TBC_POLL_INTERVAL_SECONDS): polling, merchant confirm, delivery, the two timers.

        Every order is re-read and re-checked under self._lock, so a timer can never act on a stale state
        (e.g. capture while a complaint is being inspected). One failing order never stops the others.
        """
        for order in self.db.list_orders({S.PAYMENT_CREATED}):
            await self._guarded(order.order_id, self._poll_payment)
        for order in self.db.list_orders({S.HELD}):
            await self._guarded(order.order_id, self._tick_held)
        try:  # AI-48: signed audit-head checkpoint every AUDIT_CHECKPOINT_EVERY_S (0 = off)
            maybe_checkpoint(self.audit, getattr(self.s, "AUDIT_CHECKPOINT_EVERY_S", 0))
        except Exception as exc:  # noqa: BLE001 - a checkpoint must never stop the payment loop
            log.warning("audit checkpoint failed: %s", type(exc).__name__)

    async def _guarded(self, order_id: str, step) -> None:
        try:
            await step(order_id)
        except (TbcError, ServiceError):
            pass  # the warning is already on the order; the next tick retries
        except Exception as exc:  # noqa: BLE001 - the loop must survive anything
            key = (order_id, repr(exc)[:200])
            if key not in self._tick_errors:  # log a given error once, not every 5 s
                self._tick_errors.add(key)
                self.audit.append(order_id, "orchestrator", "tick_error", {"error": repr(exc)[:500]})

    async def _poll_payment(self, order_id: str) -> None:
        order = self._order(order_id)
        if order.state != S.PAYMENT_CREATED:
            return
        deadline = timedelta(minutes=self.s.TBC_EXPIRATION_MINUTES + 1)
        timed_out = order.payment_created_at is not None and self.clock() - order.payment_created_at > deadline
        try:
            await self.refresh_payment(order_id, "poll")
        except TbcError:
            if not timed_out:
                raise
        if not timed_out:
            return
        async with self._lock:  # CLAUDE.md: poll at most 12 minutes, then give up once
            order = self._order(order_id)
            if order.state != S.PAYMENT_CREATED:
                return
            minutes = self.s.TBC_EXPIRATION_MINUTES
            self.audit.append(
                order_id, "payments", "poll_timeout", {"minutes": minutes, "tbc_status": order.tbc_status}
            )
            self._move(order, S.PAYMENT_FAILED, "payments", f"no final TBC status after {minutes} min")
            await self._release_reservation(order)

    async def _tick_held(self, order_id: str, force: bool = False) -> None:
        async with self._lock:
            order = self._order(order_id)
            if order.state != S.HELD:
                return  # e.g. a complaint moved it to INSPECTING while we waited for the lock
            if not order.merchant_order_id:
                await self._confirm_merchant_order(order)
            await self.sync_delivery(order)
            now = self.clock()
            action = None
            if order.delivered_at and now - order.delivered_at >= timedelta(hours=self.s.AUTO_CAPTURE_HOURS):
                reason = f"ჩაბარებიდან {self.s.AUTO_CAPTURE_HOURS:.0f} სთ, საჩივარი არ შემოსულა"
                action = SettlementAction(kind="capture_full", reasons_ka=[reason])
            elif (
                not order.delivered_at and order.held_at and now - order.held_at >= timedelta(days=self.s.HOLD_MAX_DAYS)
            ):
                reason = f"ბლოკიდან {self.s.HOLD_MAX_DAYS:.0f} დღე, ნივთი არ ჩაბარდა"
                action = SettlementAction(kind="release", reasons_ka=[reason])
            if action is None:
                return
            failures, next_try = self._timer_retry.get(order_id, (0, now))
            if not force and now < next_try:
                return  # TBC refused this timer recently: retry with backoff, not every tick (one audit row each)
            try:
                await self._execute(order, action, "timer")
            except (TbcError, ServiceError):
                wait = min(self.s.TBC_POLL_INTERVAL_SECONDS * 2**failures, TIMER_RETRY_MAX_S)
                self._timer_retry[order_id] = (failures + 1, now + timedelta(seconds=wait))
                raise
            self._timer_retry.pop(order_id, None)

    async def fast_forward(self, order_id: str, timer: str) -> Order:
        """Demo button: fast-forward a timer and run it right away (under the lock, like tick)."""
        async with self._lock:
            order = self._order(order_id)
            if order.state != S.HELD:
                raise ServiceError("ტაიმერები მხოლოდ HELD მდგომარეობაში მუშაობს")
            if timer == "auto_capture":
                if not order.delivered_at:
                    raise ServiceError("ჯერ ჩაბარება უნდა მოხდეს")
                order.delivered_at -= timedelta(hours=self.s.AUTO_CAPTURE_HOURS)
            elif timer == "hold_expiry":
                if order.delivered_at:
                    raise ServiceError("ნივთი უკვე ჩაბარებულია")
                order.held_at -= timedelta(days=self.s.HOLD_MAX_DAYS)
            else:
                raise ServiceError("timer: auto_capture | hold_expiry")
            self.db.save_order(order)
            self.audit.append(order_id, "human", "demo_fast_forward", {"timer": timer})
        await self._tick_held(order_id, force=True)  # a person pressed the button: no retry backoff
        return self._order(order_id)

    # =================================================================== comparison (F06)

    async def compare_products(
        self,
        query: str = "",
        max_price: float | None = None,
        category: str | None = None,
        color: str | None = None,
    ) -> dict:
        """Both merchants' products in one list: claimed vs real discount (30-day median).

        Stock here is the merchant's claim; the truth only shows on reserve. category/color filters are
        passed to the merchants only when given (old merchants keep working). A product whose name or
        category fails the injection filter is listed with a placeholder name, never the raw text.
        """
        import math

        items, blocked, errors = [], [], {}
        found: list[tuple[str, dict]] = []

        async def call(mid: str, tool: str, args: dict) -> dict:
            try:
                res = await self.merchant_call(mid, tool, args)
            except Exception as exc:  # one broken merchant must not sink the comparison
                return {"ok": False, "error": f"MERCHANT_UNAVAILABLE: {type(exc).__name__}"}
            return res if isinstance(res, dict) else {"ok": False, "error": "BAD_RESPONSE"}

        def usable(p: Any) -> bool:  # typed numbers we sort and compute on; max_price enforced here too
            price = p.get("price") if isinstance(p, dict) else None
            if not isinstance(p, dict) or not isinstance(p.get("id"), str) or isinstance(price, bool):
                return False
            if not isinstance(price, int | float) or not math.isfinite(price):
                return False
            return max_price is None or price <= max_price

        asked = []
        for mid in self.merchants:
            if mid in self.gateway.blocked_merchants:
                blocked.append(mid)
                continue
            asked.append(mid)
        args = {"query": query} | ({"max_price": max_price} if max_price is not None else {})
        args |= {k: v for k, v in (("category", category), ("color", color)) if v}
        results = await asyncio.gather(*(call(mid, "search_products", args) for mid in asked))  # one round trip
        for mid, res in zip(asked, results, strict=True):
            if res.get("ok") is False:
                errors[mid] = res.get("error")
                continue
            products = res.get("products")
            found += [(mid, p) for p in products if usable(p)] if isinstance(products, list) else []
        retriever = getattr(self, "retriever", None)  # set by the app when SEARCH_MODE=hybrid (AI-34)
        if self.s.SEARCH_MODE == "hybrid" and retriever is not None:
            # Products the lexical search missed, read live from the merchant and reduced to the typed summary
            # keys (no description, color, model or tags). Any failure: audited fallback, lexical result kept.
            from daraji_backend.retrieval.hybrid import SUMMARY_KEYS, pick_extras

            lexical = [(mid, p["id"]) for mid, p in found]
            try:
                fused = await retriever.candidates(query, max_price, category, color, lexical=lexical)
            except Exception as exc:  # Postgres or embedding API down
                self.audit.append(None, "retrieval", "fallback", {"reason": type(exc).__name__})
                fused = None
            extras = [
                (mid, pid)
                for mid, pid in pick_extras(fused or [], lexical)
                if mid in self.merchants and mid not in blocked and mid not in errors
            ]
            details = await asyncio.gather(*(call(mid, "get_product", {"product_id": pid}) for mid, pid in extras))
            for (mid, pid), res in zip(extras, details, strict=True):
                if res.get("ok") is False or res.get("id") != pid or not usable(res):
                    continue
                found.append((mid, {k: res.get(k) for k in SUMMARY_KEYS}))
        for mid, p in found:
            old = p.get("old_price")
            if isinstance(old, bool) or not isinstance(old, int | float) or not math.isfinite(old) or old <= 0:
                p = p | {"old_price": None}  # a non-numeric old price claims no discount (and must not crash)
            history = rules.price_history(mid, p["id"])
            claimed, real, median = rules.real_discount(p["price"], p.get("old_price"), history)
            honest = (
                None if not p.get("old_price") else (real is not None and claimed - real <= HONEST_DISCOUNT_GAP_PTS)
            )
            dirty = bool(injection.typed_hits({"name": p.get("name"), "category": p.get("category")}))
            items.append(
                {
                    "merchant_id": mid,
                    "merchant_name": MERCHANT_NAMES.get(mid, mid),
                    "product_id": p["id"],
                    "name": injection.QUARANTINED_NAME if dirty else p["name"],
                    "category": None if dirty else p.get("category"),
                    "price": p["price"],
                    "old_price": p.get("old_price"),
                    "claimed_discount_pct": round(claimed) if p.get("old_price") else 0,
                    "real_discount_pct": None if real is None else max(round(real), 0),
                    "median_30d": None if median is None else round(median, 2),
                    "discount_honest": honest,
                    "in_stock_claimed": p.get("in_stock"),
                    "delivery_days": p.get("delivery_days"),
                    "promo_id": p.get("promo_id"),
                }
            )
        items.sort(key=lambda x: x["price"])
        return {"query": query, "max_price": max_price, "items": items, "blocked_merchants": blocked, "errors": errors}

    # =================================================================== demo reset (F13, D08)

    async def demo_reset(self) -> dict:
        """New schema with empty tables; merchant stock reset; blocked merchants unblocked.

        The audit log is never deleted: the old chain stays in the old schema and the new one records its last hash.
        """
        if not self.s.DEMO_RESET_ENABLED:
            raise ServiceError("დემოს reset გამორთულია (DEMO_RESET_ENABLED=false)", 403)
        async with self._lock:
            old_schema = self.db.schema
            released, pending = [], []
            for o in self.db.list_orders({S.HELD, S.INSPECTING, S.HUMAN_REVIEW}):
                try:  # never leave money held in a schema nobody polls any more
                    await self._execute(o, SettlementAction(kind="release", reasons_ka=["demo reset"]), "demo_reset")
                    released.append(o.order_id)
                except ServiceError:
                    pending.append(o.order_id)
            pending += [o.order_id for o in self.db.list_orders({S.PAYMENT_CREATED})]  # expire on their own (12 min)
            new_schema = f"{self.s.DB_SCHEMA}_r{self.clock().strftime('%Y%m%d%H%M%S%f')}"
            self.audit.append(None, "human", "demo_reset_to", {"new_schema": new_schema, "released": released})
            count, last = self.audit.last_hash()
            try:  # AI-48: anchor the old chain before the schema switch
                checkpoint_now(self.audit)
            except Exception as exc:  # noqa: BLE001
                log.warning("audit checkpoint before reset failed: %s", type(exc).__name__)
            merchants = {mid: await self.merchant_call(mid, "demo_reset", {}) for mid in self.merchants}
            self.gateway.blocked_merchants.clear()
            self.db.switch_schema(new_schema)
            save_active_schema(self.s, new_schema)
            if getattr(self, "retriever", None) is not None:  # hybrid search: the new schema starts empty
                from daraji_backend.retrieval.index import rebuild_indexes

                await rebuild_indexes(self.db, getattr(self, "embedder", None))
            self.audit.append(
                None,
                "human",
                "demo_reset",
                {"previous_schema": old_schema, "previous_entries": count, "previous_last_hash": last},
            )
            return {
                "ok": True,
                "schema": new_schema,
                "previous_schema": old_schema,
                "previous_last_hash": last,
                "released_holds": released,
                "not_released": pending,
                "merchants": merchants,
            }

    # =================================================================== evidence

    def inspection_detail(self, order_id: str) -> dict:
        """AI-71: the latest Inspector verdict of an order with its meta (samples, agreement, degraded, provider).

        Read from the audit entry `inspector/verdict` (verdict fields | inspector.last_meta). MockInspector has no
        meta, so its verdicts carry samples/agreement None and degraded False. Unknown order -> ServiceError 404.
        """
        self._order(order_id)
        latest = None
        after = 0
        while True:  # entries() pages in seq order; the newest verdict is the last one seen
            page = self.audit.entries(order_id, limit=500, after_seq=after)
            latest = next((e for e in reversed(page) if e["action"] == "verdict"), latest)
            if len(page) < 500:
                break
            after = page[-1]["seq"]
        out: dict[str, Any] = {"order_id": order_id, "verdict": None, "samples": None, "agreement": None}
        out |= {"degraded": False, "provider": None, "model": None, "prompt_sha": None, "at": None}
        if latest is None:
            return out
        d = latest["detail"]
        ts = latest["ts"]
        return out | {
            "verdict": {k: d.get(k) for k in Verdict.model_fields},
            "samples": d.get("samples"),
            "agreement": d.get("agreement"),
            "degraded": bool(d.get("degraded")),
            "provider": d.get("provider"),
            "model": d.get("model"),
            "prompt_sha": d.get("prompt_sha"),
            "at": ts.isoformat() if hasattr(ts, "isoformat") else ts,
        }

    def evidence_bundle(self, order_id: str) -> dict:
        order = self._order(order_id)
        return build_bundle(
            order,
            self.db.get_mandate(order.mandate_id),
            self.db.photos(order_id),
            self.audit.order_entries(order_id),  # every entry: a 500-row page cut long histories short
            audit_head=head_snapshot(self.audit),
        )
