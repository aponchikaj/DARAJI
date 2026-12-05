"""Regression tests for the PR #1 review (Jaba): one test per finding, reproducing the reported scenario."""

from __future__ import annotations

import asyncio
from datetime import timedelta

import httpx
import pytest

from daraji_backend.agent.shopper import Shopper
from daraji_backend.ap2.bundle import verify_bundle
from daraji_backend.contracts import OrderState as S
from daraji_backend.contracts import Verdict
from daraji_backend.orchestrator.app import build_service
from daraji_backend.orchestrator.pg import connect
from daraji_backend.orchestrator.service import ServiceError, load_active_schema
from daraji_backend.payments.tbc import TbcError
from daraji_backend.policy import settlement

V_OK = dict(product_match="match", damage="none", evidence_quality="clear")


async def upload(h, order_id, marker, extra=b""):
    return await h.service.submit_photos(order_id, [(b"JPEG DARAJI:" + marker.encode() + extra, "image/jpeg")])


def actions(h, order_id):
    return [e["action"] for e in h.service.audit.entries(order_id)]


# --- 1. auto-capture must not charge while a complaint is being inspected


async def test_1_tick_does_not_capture_during_inspection(h):
    order = await h.held()
    await h.service.demo_deliver(order.order_id)
    o = h.service.db.get_order(order.order_id)
    o.delivered_at -= timedelta(hours=25)  # the 24 h timer is already due
    h.service.db.save_order(o)

    gate = asyncio.Event()

    class SlowInspector:
        async def inspect(self, order, photos):
            await gate.wait()  # the LLM is "thinking" while submit_photos holds the lock
            return Verdict(damage="major", confidence=0.95, **{k: v for k, v in V_OK.items() if k != "damage"})

    h.service.inspector = SlowInspector()
    complaint = asyncio.create_task(upload(h, order.order_id, "broken"))
    await asyncio.sleep(0.05)
    tick = asyncio.create_task(h.service.tick())  # waits for the lock
    await asyncio.sleep(0.05)
    gate.set()
    await complaint
    await tick
    final = h.service.db.get_order(order.order_id)
    assert final.state == S.RELEASED  # the verdict won, the timer did nothing
    assert (await h.tbc_status(order.pay_id))["status"] == "Returned"
    assert "tbc_completion" not in actions(h, order.order_id)


async def test_1_execute_refuses_invalid_transition_before_money(h):
    order = await h.buy("A-101")  # PAYMENT_CREATED: capture is not a valid next state
    from daraji_backend.contracts import SettlementAction

    async with h.service._lock:
        with pytest.raises(ServiceError):
            await h.service._execute(order, SettlementAction(kind="capture_full"), "timer")
    assert "tbc_completion" not in actions(h, order.order_id)


async def test_1_fast_forward_runs_under_the_lock(h):
    order = await h.held()
    await h.service.demo_deliver(order.order_id)
    await upload(h, order.order_id, "blurry")  # INSPECTING now
    with pytest.raises(ServiceError):
        await h.service.fast_forward(order.order_id, "auto_capture")
    assert h.service.db.get_order(order.order_id).state == S.INSPECTING


# --- 2. low-confidence "fine" never captures in full


@pytest.mark.parametrize(
    "damage,attempt,kind",
    [("none", 1, "ask_more_evidence"), ("none", 3, "human_review"), ("minor", 1, "ask_more_evidence")],
)
def test_2_low_confidence_is_not_captured(damage, attempt, kind):
    v = Verdict(product_match="match", damage=damage, evidence_quality="clear", confidence=0.3)
    action = settlement.decide(v, total=129, auto_refund_limit=300, attempt=attempt, fraud_signals=[])
    assert action.kind == kind


def test_2_confident_fine_still_captures():
    v = Verdict(confidence=0.9, **V_OK)
    assert settlement.decide(v, total=129, auto_refund_limit=300, attempt=1, fraud_signals=[]).kind == "capture_full"


async def test_2_end_to_end_low_confidence_keeps_the_hold(h):
    order = await h.held()
    await h.service.demo_deliver(order.order_id)
    h.inspector.next_verdicts = [Verdict(confidence=0.3, **V_OK)]
    res = await upload(h, order.order_id, "ok")
    assert res["action"].kind == "ask_more_evidence"
    assert (await h.tbc_status(order.pay_id))["status"] == "WaitingConfirm"


# --- 3. a failed confirm_order is retried


async def test_3_confirm_order_failure_is_retried_by_tick(h):
    real = h.service.merchants["merchant_a"]

    class Flaky:
        fails = 1

        async def call(self, tool, args):
            if tool == "confirm_order" and self.fails:
                self.fails -= 1
                return {"ok": False, "error": "MERCHANT_UNAVAILABLE"}
            return await real.call(tool, args)

    h.service.merchants["merchant_a"] = Flaky()
    order = await h.held()
    assert order.merchant_order_id is None and "confirm_order failed" in order.warning
    await h.service.tick()
    order = h.service.db.get_order(order.order_id)
    assert order.merchant_order_id and order.warning is None
    await h.service.demo_deliver(order.order_id)  # delivery works again


# --- 4. a failed TBC create does not block the mandate


async def test_4_tbc_create_failure_frees_the_mandate(h):
    mandate_id = h.mandate()
    real_create = h.service.gateway._tbc.create_payment

    async def boom(**kw):
        raise TbcError(503, {"title": "Service Unavailable", "detail": "down"})

    h.service.gateway._tbc.create_payment = boom
    with pytest.raises(ServiceError):
        await h.buy("A-101", mandate_id=mandate_id)
    failed = h.service.db.list_orders(mandate_id=mandate_id)[0]
    assert failed.state == S.DENIED and failed.warning
    assert h.cores["merchant_a"].catalog["A-101"]["real_stock"] == 5  # reservation released

    h.service.gateway._tbc.create_payment = real_create
    retry = await h.buy("A-101", mandate_id=mandate_id)  # the same mandate still works
    assert retry.state == S.PAYMENT_CREATED


# --- 5. network errors become TbcError; tick survives; capture is reconciled


async def test_5_network_error_is_a_tbc_error():
    from daraji_backend.payments.tbc import TbcClient

    def down(request):
        raise httpx.ConnectError("unreachable")

    tbc = TbcClient("http://tbc", "k", "c", "s", transport=httpx.MockTransport(down))
    with pytest.raises(TbcError) as e:
        await tbc.get_payment("x")
    assert e.value.http_status == 0
    await tbc.aclose()


async def test_5_tick_survives_tbc_outage_and_other_orders_still_settle(h):
    stuck = await h.buy("A-103")  # PAYMENT_CREATED: its poll will hit the outage
    held = await h.held()
    await h.service.demo_deliver(held.order_id)
    o = h.service.db.get_order(held.order_id)
    o.delivered_at -= timedelta(hours=25)
    h.service.db.save_order(o)

    real_get = h.service.gateway._tbc.get_payment

    async def get_down(pay_id):
        if pay_id == stuck.pay_id:
            raise TbcError(0, {"title": "network error"})
        return await real_get(pay_id)

    h.service.gateway._tbc.get_payment = get_down
    await h.service.tick()  # the first order's poll fails; the loop goes on
    assert h.service.db.get_order(held.order_id).state == S.CAPTURED
    assert h.service.db.get_order(stuck.order_id).state == S.PAYMENT_CREATED


async def test_5_tick_survives_unexpected_exception_and_logs_once(h):
    order = await h.buy("A-101")

    async def explode(order_id, source="poll"):
        raise RuntimeError("bug")

    h.service.refresh_payment = explode
    await h.service.tick()
    await h.service.tick()
    assert actions(h, order.order_id).count("tick_error") == 1


async def test_5_capture_that_went_through_is_reconciled(h):
    order = await h.held()
    await h.service.demo_deliver(order.order_id)
    real_complete = h.service.gateway._tbc.complete

    async def complete_then_drop(pay_id, amount):
        await real_complete(pay_id, amount)  # TBC captured...
        raise TbcError(0, {"title": "network error"})  # ...but the answer never arrived

    h.service.gateway._tbc.complete = complete_then_drop
    o = await h.service.confirm_ok(order.order_id)
    assert o.state == S.CAPTURED and (await h.tbc_status(order.pay_id))["status"] == "Succeeded"


async def test_5_unknown_capture_outcome_keeps_state_and_warns(h):
    order = await h.held()
    await h.service.demo_deliver(order.order_id)

    async def down(*a, **k):
        raise TbcError(0, {"title": "network error"})

    h.service.gateway._tbc.complete = down
    h.service.gateway._tbc.get_payment = down
    with pytest.raises(ServiceError):
        await h.service.confirm_ok(order.order_id)
    o = h.service.db.get_order(order.order_id)
    assert o.state == S.HELD and "უცნობია" in o.warning


# --- 6. polling ends after the TBC expiry window


async def test_6_poll_timeout_fails_once_and_releases(h):
    order = await h.buy("A-101")
    o = h.service.db.get_order(order.order_id)
    o.payment_created_at -= timedelta(minutes=14)  # TBC still says Created
    h.service.db.save_order(o)
    await h.service.tick()
    await h.service.tick()
    await h.service.tick()
    o = h.service.db.get_order(order.order_id)
    assert o.state == S.PAYMENT_FAILED
    assert actions(h, order.order_id).count("poll_timeout") == 1
    assert h.cores["merchant_a"].catalog["A-101"]["real_stock"] == 5
    again = await h.buy("A-101", mandate_id=o.mandate_id)  # P10 no longer blocks the mandate
    assert again.decision.outcome == "ALLOW"


async def test_6_quiet_polls_write_nothing(h):
    order = await h.buy("A-101")
    before = len(actions(h, order.order_id))
    for _ in range(5):
        await h.service.tick()  # status stays Created
    assert len(actions(h, order.order_id)) == before


# --- 7. an unexpected tool error never breaks the chat session


async def test_7_unexpected_tool_error_keeps_session_usable(h):
    from types import SimpleNamespace as NS

    class LLM:
        def __init__(self):
            self.turns = 0

        async def chat(self, *, system, messages, tools):
            self.turns += 1
            if self.turns == 1:
                return NS(
                    content=[
                        NS(
                            type="tool_use",
                            id="t1",
                            name="create_checkout",
                            input={"merchant_id": "merchant_a", "reservation_id": "R"},
                        )
                    ],
                    stop_reason="tool_use",
                )
            last = messages[-1]["content"]
            assert isinstance(last, list) and last[0]["type"] == "tool_result"  # every tool_use got an answer
            return NS(content=[NS(type="text", text="სხვა გზას ვცდი")], stop_reason="end_turn")

    async def broken(*a, **k):
        raise RuntimeError("jwt.DecodeError")

    shopper = Shopper(h.service, LLM())
    shopper._t_create_checkout = broken
    out = await shopper.chat("s", "x")
    assert out["reply"] == "სხვა გზას ვცდი" and not out.get("error")
    assert any(e["action"] == "tool_error" for e in h.service.audit.entries())


# --- 8. demo reset survives a restart and releases holds


async def test_8_reset_is_persisted_and_holds_released(h, tmp_path):
    order = await h.held()
    res = await h.service.demo_reset()
    assert res["released_holds"] == [order.order_id]
    assert (await h.tbc_status(order.pay_id))["status"] == "Returned"
    assert load_active_schema(h.service.s) == res["schema"]
    # a restart builds a new service: it must come back on the reset schema
    restarted, _ = build_service(h.service.s, merchants=h.service.merchants, inspector=h.inspector)
    assert restarted.db.schema == res["schema"] and restarted.db.list_orders() == []
    restarted.db.close()


def test_8_active_schema_ignored_when_reset_disabled(h):
    from daraji_backend.orchestrator.service import save_active_schema

    save_active_schema(h.service.s, h.service.s.DB_SCHEMA + "_r1")
    h.service.s.DEMO_RESET_ENABLED = False
    assert load_active_schema(h.service.s) == h.service.s.DB_SCHEMA


# --- 9. the transaction pooler is refused


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://postgres.abc:pw@aws-0-eu-central-1.pooler.supabase.com:6543/postgres",
        "postgresql://u:p@db.example.com:6543/postgres",
    ],
)
def test_9_transaction_pooler_refused(url):
    with pytest.raises(ValueError, match="transaction pooler"):
        connect(url, "public")


# --- 10. verify_bundle catches removed mandates and foreign receipts


async def test_10_bundle_without_mandates_fails(h):
    order = await h.held()
    bundle = h.service.evidence_bundle(order.order_id)
    assert verify_bundle(bundle)["ok"]
    stripped = dict(bundle, checkout_mandate=None, payment_mandate=None)
    problems = verify_bundle(stripped)["problems"]
    assert any("payment_mandate: missing" in p for p in problems)
    assert any("not tied" in p for p in problems)


async def test_10_foreign_receipts_fail(h):
    a = await h.held("A-101")
    b = await h.held("A-103")
    bundle = h.service.evidence_bundle(a.order_id)
    bundle["receipts"] = h.service.evidence_bundle(b.order_id)["receipts"]
    problems = verify_bundle(bundle)["problems"]
    assert any("not tied" in p for p in problems) and any("payId differs" in p for p in problems)


# --- 1 (race). tick saw HELD, then a complaint landed while it waited for the lock


async def test_1_timer_race_complaint_lands_while_tick_waits(h):
    order = await h.held()
    await h.service.demo_deliver(order.order_id)
    o = h.service.db.get_order(order.order_id)
    o.delivered_at -= timedelta(hours=25)  # auto-capture is due
    h.service.db.save_order(o)

    await h.service._lock.acquire()  # submit_photos holds the lock
    tick = asyncio.create_task(h.service.tick())  # lists the order as HELD, then waits
    await asyncio.sleep(0.3)
    o = h.service.db.get_order(order.order_id)
    o.state = S.INSPECTING  # the complaint lands meanwhile
    h.service.db.save_order(o)
    h.service._lock.release()
    await tick

    assert "tbc_completion" not in actions(h, order.order_id)
    assert h.service.db.get_order(order.order_id).state == S.INSPECTING


# --- re-review A. no preAuth: a partial capture is a refund; a lost answer must not become a full capture


async def no_preauth_discount_offer(h):
    order = await h.buy("A-101")
    h.emulator.state.payments[order.pay_id]["preAuth"] = False  # sandbox without preAuth: charged at once
    order = await h.pay(order)
    assert order.state == S.HELD and order.tbc_status == "Succeeded"
    await h.service.demo_deliver(order.order_id)
    await upload(h, order.order_id, "minor")
    o = h.service.db.get_order(order.order_id)
    assert o.pending_offer is not None
    return o


async def test_A_refund_that_went_through_is_reconciled_once(h):
    o = await no_preauth_discount_offer(h)
    real_cancel = h.service.gateway._tbc.cancel
    calls = []

    async def cancel_then_drop(pay_id, amount=None):
        calls.append(amount)
        await real_cancel(pay_id, amount)  # TBC refunded...
        raise TbcError(0, {"title": "network error"})  # ...but the answer never arrived

    h.service.gateway._tbc.cancel = cancel_then_drop
    final = await h.service.answer_offer(o.order_id, True)
    assert final.state == S.PARTIAL_CAPTURED
    assert final.confirmed_amount == pytest.approx(o.pending_offer)
    p = await h.tbc_status(o.pay_id)
    assert p["status"] == "PartialReturned"
    assert p["returnedAmount"] == pytest.approx(o.total - o.pending_offer)
    assert len(calls) == 1  # refunded exactly once
    assert "tbc_refund" in actions(h, o.order_id)  # same audit trail as a refund that answered


async def test_A_refund_that_never_happened_is_not_a_full_capture(h):
    o = await no_preauth_discount_offer(h)
    real_cancel = h.service.gateway._tbc.cancel

    async def drop(pay_id, amount=None):
        raise TbcError(0, {"title": "network error"})

    h.service.gateway._tbc.cancel = drop
    with pytest.raises(ServiceError):
        await h.service.answer_offer(o.order_id, True)
    after = h.service.db.get_order(o.order_id)
    assert after.state == o.state  # not CAPTURED: the buyer keeps the discount they accepted
    assert after.pending_offer == o.pending_offer  # the offer can be accepted again
    assert (await h.tbc_status(o.pay_id))["returnedAmount"] == 0

    h.service.gateway._tbc.cancel = real_cancel  # TBC is back: the retry refunds once
    final = await h.service.answer_offer(o.order_id, True)
    assert final.state == S.PARTIAL_CAPTURED
    assert (await h.tbc_status(o.pay_id))["returnedAmount"] == pytest.approx(o.total - o.pending_offer)


async def test_A_refund_outcome_unknown_then_retry_refunds_once(h):
    o = await no_preauth_discount_offer(h)
    tbc = h.service.gateway._tbc
    real_cancel, real_get = tbc.cancel, tbc.get_payment

    refunded = []

    async def cancel_then_drop(pay_id, amount=None):
        await real_cancel(pay_id, amount)  # TBC refunded...
        refunded.append(amount)
        raise TbcError(0, {"title": "network error"})  # ...the answer was lost

    async def down_after_refund(pay_id):
        if refunded:
            raise TbcError(0, {"title": "network error"})  # ...and the status read after it fails too
        return await real_get(pay_id)  # the pre-refund read still works

    tbc.cancel, tbc.get_payment = cancel_then_drop, down_after_refund
    with pytest.raises(ServiceError):
        await h.service.answer_offer(o.order_id, True)
    assert len(refunded) == 1  # the scenario really happened: refund sent, outcome unknown
    assert h.service.db.get_order(o.order_id).state == o.state

    tbc.cancel, tbc.get_payment = real_cancel, real_get  # TBC is back, the buyer accepts again
    final = await h.service.answer_offer(o.order_id, True)
    assert final.state == S.PARTIAL_CAPTURED
    assert (await h.tbc_status(o.pay_id))["returnedAmount"] == pytest.approx(o.total - o.pending_offer)  # once
    assert len(refunded) == 1


async def test_A_retry_with_another_amount_after_unknown_refund_does_not_refund_again(h):
    o = await no_preauth_discount_offer(h)
    tbc = h.service.gateway._tbc
    real_cancel, real_get = tbc.cancel, tbc.get_payment
    refunded = []

    async def cancel_then_drop(pay_id, amount=None):
        await real_cancel(pay_id, amount)
        refunded.append(amount)
        raise TbcError(0, {"title": "network error"})

    async def down_after_refund(pay_id):
        if refunded:
            raise TbcError(0, {"title": "network error"})
        return await real_get(pay_id)

    tbc.cancel, tbc.get_payment = cancel_then_drop, down_after_refund
    with pytest.raises(ServiceError):
        await h.service.answer_offer(o.order_id, True)  # refund A landed, outcome unknown
    tbc.cancel, tbc.get_payment = real_cancel, real_get

    await h.service.answer_offer(o.order_id, False)  # buyer declines -> human review
    with pytest.raises(ServiceError):
        await h.service.human_decision(o.order_id, "capture_partial", round(o.total * 0.5, 2))  # amount B != A
    after = h.service.db.get_order(o.order_id)
    assert after.state == S.HUMAN_REVIEW and "დაბრუნებულია" in after.warning  # stopped, told the human why
    assert (await h.tbc_status(o.pay_id))["returnedAmount"] == pytest.approx(o.total - o.pending_offer)  # only A


# --- reconcile on the preAuth path: amount must be known, and a different amount is flagged


async def _review_order(h):
    order = await h.held()
    o = h.service.db.get_order(order.order_id)
    for step in (S.INSPECTING, S.HUMAN_REVIEW):  # the legal path; the DB refuses HELD -> HUMAN_REVIEW (D05)
        o.state = step
        h.service.db.save_order(o)
    return o


def _capture_then_drop(h, amount_tbc_keeps=None):
    real_complete = h.service.gateway._tbc.complete

    async def complete(pay_id, amount):
        await real_complete(pay_id, amount_tbc_keeps or amount)
        raise TbcError(0, {"title": "network error"})

    h.service.gateway._tbc.complete = complete


async def test_reconcile_matching_amount_writes_receipt_and_audit(h):
    order = await _review_order(h)
    _capture_then_drop(h)
    o = await h.service.human_decision(order.order_id, "capture_partial", 109.65)
    assert o.state == S.PARTIAL_CAPTURED and o.confirmed_amount == pytest.approx(109.65) and o.warning is None
    assert "tbc_reconciled" in actions(h, order.order_id)
    assert verify_bundle(h.service.evidence_bundle(order.order_id))["ok"]


async def test_reconcile_different_amount_settles_to_truth_and_flags(h):
    order = await _review_order(h)
    _capture_then_drop(h, amount_tbc_keeps=129.0)  # asked for 109.65, TBC kept the full amount
    o = await h.service.human_decision(order.order_id, "capture_partial", 109.65)
    assert o.state == S.CAPTURED and o.confirmed_amount == 129.0
    assert "მოსალოდნელი იყო 109.65" in o.warning
    assert "tbc_amount_mismatch" in actions(h, order.order_id)


async def test_reconcile_full_capture_that_kept_less_is_partial_and_flagged(h):
    order = await _review_order(h)
    _capture_then_drop(h, amount_tbc_keeps=100.0)
    o = await h.service.human_decision(order.order_id, "capture_full")
    assert o.state == S.PARTIAL_CAPTURED and o.confirmed_amount == 100.0 and "მოსალოდნელი იყო 129.00" in o.warning


async def test_reconcile_unknown_amount_keeps_state(h):
    order = await _review_order(h)
    _capture_then_drop(h)
    real_get = h.service.gateway._tbc.get_payment

    async def get_without_amount(pay_id):
        p = await real_get(pay_id)
        p.confirmed_amount = None
        return p

    h.service.gateway._tbc.get_payment = get_without_amount
    with pytest.raises(ServiceError, match="თანხა უცნობია"):
        await h.service.human_decision(order.order_id, "capture_full")
    o = h.service.db.get_order(order.order_id)
    assert o.state == S.HUMAN_REVIEW and "თანხა უცნობია" in o.warning  # pre-fix: PARTIAL_CAPTURED on a guess
