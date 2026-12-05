"""B15: the complaint on this order is the first one + states where upload is refused."""

from __future__ import annotations

import psycopg
import pytest

from daraji_backend.contracts import OrderState as S
from daraji_backend.orchestrator.service import ServiceError


async def upload(h, order_id, marker, extra=b""):
    return await h.service.submit_photos(order_id, [(b"JPEG DARAJI:" + marker.encode() + extra, "image/jpeg")])


async def test_extra_photos_in_same_complaint_are_not_a_new_complaint(h):
    order = await h.held()
    await h.service.demo_deliver(order.order_id)
    await upload(h, order.order_id, "blurry", b"1")
    res = await upload(h, order.order_id, "ok", b"2")  # same complaint, better shot
    assert res["order"].complaint_count == 1
    assert "repeat_complaint" not in res["order"].fraud_signals
    assert res["order"].state == S.CAPTURED


async def test_second_complaint_on_same_order_goes_to_human(h):
    order = await h.held()
    await h.service.demo_deliver(order.order_id)
    await upload(h, order.order_id, "blurry", b"1")
    # state put back to HELD from outside: the database refuses it through the app (D05) ...
    o = h.service.db.get_order(order.order_id)
    o.state = S.HELD
    with pytest.raises(psycopg.errors.CheckViolation, match="not an allowed transition"):
        h.service.db.save_order(o)
    # ... so simulate a superuser editing the table by hand with the guard switched off
    h.service.db.conn.execute("ALTER TABLE orders DISABLE TRIGGER orders_transition")
    h.service.db.save_order(o)
    h.service.db.conn.execute("ALTER TABLE orders ENABLE TRIGGER orders_transition")
    res = await upload(h, order.order_id, "broken", b"2")
    assert "repeat_complaint" in res["order"].fraud_signals
    assert res["order"].state == S.HUMAN_REVIEW
    assert (await h.tbc_status(order.pay_id))["status"] == "WaitingConfirm"  # no automatic release happened


async def test_complaint_before_delivery_is_fraud_signal(h):
    order = await h.held()
    res = await upload(h, order.order_id, "broken")
    assert "order_not_delivered" in res["order"].fraud_signals and res["order"].state == S.HUMAN_REVIEW


@pytest.mark.parametrize("marker,final", [("ok", S.CAPTURED), ("broken", S.RELEASED)])
async def test_no_upload_after_settlement(h, marker, final):
    order = await h.held()
    await h.service.demo_deliver(order.order_id)
    assert (await upload(h, order.order_id, marker))["order"].state == final
    with pytest.raises(ServiceError):
        await upload(h, order.order_id, "broken", b"again")


async def test_no_upload_in_human_review(h):
    order = await h.held()
    await h.service.demo_deliver(order.order_id)
    h.inspector.next_verdicts = [None, None]
    assert (await upload(h, order.order_id, "ok"))["order"].state == S.HUMAN_REVIEW
    with pytest.raises(ServiceError):
        await upload(h, order.order_id, "broken")


async def test_no_upload_while_discount_offer_pending(h):
    order = await h.held()
    await h.service.demo_deliver(order.order_id)
    assert (await upload(h, order.order_id, "minor"))["order"].pending_offer == pytest.approx(109.65)
    with pytest.raises(ServiceError):
        await upload(h, order.order_id, "broken")


async def test_declined_offer_goes_to_human_and_blocks_upload(h):
    order = await h.held()
    await h.service.demo_deliver(order.order_id)
    await upload(h, order.order_id, "minor")
    assert (await h.service.answer_offer(order.order_id, accept=False)).state == S.HUMAN_REVIEW
    with pytest.raises(ServiceError):
        await upload(h, order.order_id, "broken")


async def test_no_upload_before_payment_held(h):
    order = await h.buy("A-101")  # PAYMENT_CREATED
    with pytest.raises(ServiceError):
        await upload(h, order.order_id, "broken")
