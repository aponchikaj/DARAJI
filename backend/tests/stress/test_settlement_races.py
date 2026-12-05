"""Photo complaints racing the timers (24 h auto capture, 7 d release): one settlement, legal final state."""

from __future__ import annotations

import asyncio
import random

from daraji_backend.contracts import OrderState as S
from daraji_backend.orchestrator.service import ServiceError
from tests.stress._helpers import TBC_FOR_STATE, SettlementCounter, assert_chain

LEGAL_AFTER_HELD = {S.HELD, S.INSPECTING, S.CAPTURED, S.PARTIAL_CAPTURED, S.RELEASED, S.HUMAN_REVIEW}
PHOTO = b"\xff\xd8\xff\xe0FAKEJPEG DARAJI:"


def _photo(marker: str, salt: int) -> list[tuple[bytes, str]]:
    return [(PHOTO + marker.encode() + f" #{salt}".encode(), "image/jpeg")]


def _check(h, counter: SettlementCounter, order_ids: list[str]) -> dict[S, int]:
    per_pay = counter.per_pay_id()
    states: dict[S, int] = {}
    for oid in order_ids:
        o = h.service.db.get_order(oid)
        assert o.state in LEGAL_AFTER_HELD, o.state
        assert per_pay.get(o.pay_id, 0) <= 1, f"{oid}: {per_pay.get(o.pay_id)} TBC settlement calls"
        tbc = h.emulator.state.payments[o.pay_id]["status"]
        assert tbc in TBC_FOR_STATE[o.state], (oid, o.state, tbc)
        settled = o.state in (S.CAPTURED, S.PARTIAL_CAPTURED, S.RELEASED)
        assert settled == (per_pay.get(o.pay_id, 0) == 1), (oid, o.state, per_pay.get(o.pay_id))
        states[o.state] = states.get(o.state, 0) + 1
    return states


async def _held_orders(h, n: int, deliver: bool) -> list[str]:
    ids = []
    for _ in range(n):
        order = await h.held("A-201")  # 25 GEL: far below every limit
        assert order.state == S.HELD and order.merchant_order_id, order
        if deliver:
            await h.service.demo_deliver(order.order_id)
        ids.append(order.order_id)
    return ids


async def _race(h, tasks: list) -> None:
    random.Random(len(tasks)).shuffle(tasks)
    results = await asyncio.gather(*tasks, return_exceptions=True)
    bad = [r for r in results if isinstance(r, BaseException) and not isinstance(r, ServiceError)]
    assert not bad, bad


async def test_broken_photo_races_the_24h_auto_capture(h):
    ids = await _held_orders(h, 8, deliver=True)
    counter = SettlementCounter(h)
    tasks = []
    for i, oid in enumerate(ids):
        tasks += [
            h.service.submit_photos(oid, _photo("broken", i)),
            h.service.fast_forward(oid, "auto_capture"),
            h.service.confirm_ok(oid),
        ]
    tasks += [h.service.tick() for _ in range(4)]
    await _race(h, tasks)
    for _ in range(2):  # later ticks must not settle anything a second time
        await h.service.tick()
    states = _check(h, counter, ids)
    assert S.HELD not in states and S.INSPECTING not in states, states
    print(f"\n[photo vs auto-capture] final states: { {k.value: v for k, v in states.items()} }")
    assert_chain(h)


async def test_photo_races_the_7d_release_on_undelivered_orders(h):
    ids = await _held_orders(h, 8, deliver=False)
    counter = SettlementCounter(h)
    tasks = []
    for i, oid in enumerate(ids):
        tasks += [
            h.service.submit_photos(oid, _photo("ok", i)),  # not delivered: a fraud signal, never a capture
            h.service.fast_forward(oid, "hold_expiry"),
        ]
    tasks += [h.service.tick() for _ in range(4)]
    await _race(h, tasks)
    await h.service.tick()
    states = _check(h, counter, ids)
    assert S.CAPTURED not in states and S.PARTIAL_CAPTURED not in states, states  # never captured undelivered
    assert set(states) <= {S.RELEASED, S.HUMAN_REVIEW}, states
    assert_chain(h)


async def test_double_submissions_and_offer_answers_settle_once(h):
    """Minor damage -> discount offer; accept/decline clicks and extra photos race each other and the timer."""
    ids = await _held_orders(h, 6, deliver=True)
    counter = SettlementCounter(h)
    await _race(h, [h.service.submit_photos(oid, _photo("minor", i)) for i, oid in enumerate(ids)])
    offered = [oid for oid in ids if h.service.db.get_order(oid).pending_offer is not None]
    assert offered, [h.service.db.get_order(oid).state for oid in ids]
    tasks = []
    for i, oid in enumerate(offered):
        tasks += [
            h.service.answer_offer(oid, True),
            h.service.answer_offer(oid, True),
            h.service.answer_offer(oid, False),
            h.service.submit_photos(oid, _photo("broken", 100 + i)),
            h.service.fast_forward(oid, "auto_capture"),
        ]
    tasks += [h.service.tick() for _ in range(3)]
    await _race(h, tasks)
    states = _check(h, counter, ids)
    for oid in offered:
        o = h.service.db.get_order(oid)
        if o.state == S.PARTIAL_CAPTURED:
            assert h.emulator.state.payments[o.pay_id]["confirmedAmount"] < o.total
    print(f"\n[offer races] final states: { {k.value: v for k, v in states.items()} }")
    assert_chain(h)


async def test_human_console_double_clicks_settle_once(h):
    ids = await _held_orders(h, 5, deliver=True)
    counter = SettlementCounter(h)
    for i, oid in enumerate(ids):  # unclear photos until the retries run out -> human review
        for attempt in range(4):
            if h.service.db.get_order(oid).state == S.HUMAN_REVIEW:
                break
            await h.service.submit_photos(oid, _photo("blurry", 10 * i + attempt))
    review = [oid for oid in ids if h.service.db.get_order(oid).state == S.HUMAN_REVIEW]
    assert review, [h.service.db.get_order(oid).state for oid in ids]
    tasks = []
    for oid in review:
        tasks += [
            h.service.human_decision(oid, "capture_full"),
            h.service.human_decision(oid, "release"),
            h.service.human_decision(oid, "capture_partial", 10.0),
            h.service.human_decision(oid, "capture_full"),
        ]
    tasks += [h.service.tick() for _ in range(3)]
    await _race(h, tasks)
    states = _check(h, counter, ids)
    assert S.HUMAN_REVIEW not in states
    assert_chain(h)
