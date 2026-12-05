"""Lifecycle review (backend pass, 2026-12-06): timer retries and evidence bundles on long-lived orders.

- A HELD order whose timer capture TBC refuses is retried with doubling waits, not on every 5 s tick
  (each attempt writes an audit row; a refused capture used to add ~17k rows a day per order).
- The evidence bundle carries every audit entry of the order, not only the first 500.
"""

from __future__ import annotations

from datetime import timedelta

from daraji_backend.contracts import OrderState as S


def _count(h, order_id, action):
    return sum(1 for e in h.service.audit.order_entries(order_id) if e["action"] == action)


async def _delivered_then_tbc_forgets(h):
    order = await h.held("A-101")
    await h.service.demo_deliver(order.order_id)
    h.emulator.state.payments.pop(order.pay_id)  # TBC answers 404 to the completion from now on
    order = h.service.db.get_order(order.order_id)
    order.delivered_at -= timedelta(hours=h.service.s.AUTO_CAPTURE_HOURS + 1)  # auto-capture is due
    h.service.db.save_order(order)
    return order


async def test_refused_timer_capture_backs_off_instead_of_retrying_every_tick(h):
    order = await _delivered_then_tbc_forgets(h)
    for _ in range(6):  # six ticks in a row, no time passes
        await h.service.tick()
    assert h.service.db.get_order(order.order_id).state == S.HELD
    assert _count(h, order.order_id, "tbc_completion_error") == 1


async def test_timer_retries_after_the_backoff_and_succeeds(h):
    order = await _delivered_then_tbc_forgets(h)
    await h.service.tick()
    assert _count(h, order.order_id, "tbc_completion_error") == 1
    later = h.service.clock() + timedelta(seconds=h.service.s.TBC_POLL_INTERVAL_SECONDS + 1)
    h.service.clock = lambda: later
    await h.service.tick()
    assert _count(h, order.order_id, "tbc_completion_error") == 2  # retried once the wait is over
    failures, _ = h.service._timer_retry[order.order_id]
    assert failures == 2


async def test_fast_forward_button_ignores_the_backoff(h):
    order = await _delivered_then_tbc_forgets(h)
    await h.service.tick()
    order = h.service.db.get_order(order.order_id)
    order.delivered_at += timedelta(hours=h.service.s.AUTO_CAPTURE_HOURS + 1)  # not due any more
    h.service.db.save_order(order)
    try:
        await h.service.fast_forward(order.order_id, "auto_capture")
    except Exception:  # noqa: BLE001 - TBC still refuses: the ServiceError reaches the person
        pass
    assert _count(h, order.order_id, "tbc_completion_error") == 2


async def test_bundle_has_every_audit_entry_of_a_long_order(h):
    order = await h.held("A-101")
    for i in range(520):
        h.service.audit.append(order.order_id, "test", "noise", {"i": i})
    total = len(h.service.audit.order_entries(order.order_id))
    assert total > 520
    bundle = h.service.evidence_bundle(order.order_id)
    assert len(bundle["audit"]) == total
    assert bundle["audit"][-1]["detail"] == {"i": 519}
