"""Audit chain under concurrent writers (tasks, threads, a second connection) and SSE channel hygiene."""

from __future__ import annotations

import asyncio
import json
import random

from daraji_backend.agent.events import EventHub
from daraji_backend.orchestrator.db import DB
from tests.stress._helpers import assert_chain


async def test_audit_appends_from_many_writers_keep_one_linked_chain(h):
    db = h.service.db
    other = DB(db.url, db.schema)  # a second connection = a second process writing the same chain
    try:
        start = len(assert_chain(h))
        tasks_n, threads_n, per = 50, 16, 15

        async def task_writer(i: int):
            for k in range(per):
                await asyncio.sleep(0)
                h.service.audit.append(f"T-{i}", "stress", "task", {"i": i, "k": k})

        def thread_writer(log, i: int):
            for k in range(per):
                if k % 5 == 0:
                    with (db if log is db.audit else other).transaction():  # pipeline mode: queued append
                        log.append(f"X-{i}", "stress", "tx", {"i": i, "k": k, "text": "ქართული ✓"})
                else:
                    log.append(f"X-{i}", "stress", "thread", {"i": i, "k": k})

        jobs = [task_writer(i) for i in range(tasks_n)]
        jobs += [asyncio.to_thread(thread_writer, (db.audit, other.audit)[i % 2], i) for i in range(threads_n)]
        random.Random(5).shuffle(jobs)
        await asyncio.gather(*jobs)
        rows = assert_chain(h)
        assert len(rows) - start == (tasks_n + threads_n) * per
        ok, broken = other.audit.verify_chain(full=True)  # the other writer sees the same intact chain
        assert ok, broken
        for i in range(tasks_n):  # per writer, its own entries keep their order
            ks = [r["detail"]["k"] for r in rows if r["order_id"] == f"T-{i}"]
            assert ks == list(range(per))
    finally:
        other.close()


async def _consume(hub: EventHub, sid: str, got: list, stop: asyncio.Event, since=None):
    async def gone() -> bool:
        return stop.is_set()

    async for chunk in hub.stream(sid, since, gone, heartbeat_s=0.01, idle_s=10):
        if chunk.startswith("id:"):
            got.append(json.loads(chunk.split("data: ", 1)[1]))


async def test_sse_many_subscribers_and_a_publisher_leave_no_channels_behind():
    hub = EventHub()
    live = [f"s{i}" for i in range(20)]
    ghosts = [f"ghost{i}" for i in range(30)]  # streams of sessions nobody publishes to
    stop = asyncio.Event()
    got: dict[tuple[str, int], list] = {}
    tasks = []
    for sid in live:
        for k in range(10):
            got[(sid, k)] = []
            tasks.append(asyncio.create_task(_consume(hub, sid, got[(sid, k)], stop)))
    for sid in ghosts:
        tasks.append(asyncio.create_task(_consume(hub, sid, [], stop)))
    await asyncio.sleep(0.02)
    assert sum(hub.subscribers(sid) for sid in live) == 200

    async def publisher(sid: str):
        hub.turn_started(sid)
        for i in range(25):
            hub.publish(sid, "step", {"i": i})
            await asyncio.sleep(0)
        hub.publish(sid, "final", {"turn": 1})

    await asyncio.gather(*(publisher(sid) for sid in live))
    # wait for delivery instead of a fixed sleep: every live subscriber has its final event (max 5 s)
    deadline = asyncio.get_running_loop().time() + 5
    while asyncio.get_running_loop().time() < deadline:
        if all(events and events[-1] == {"turn": 1} for (sid, _), events in got.items() if sid in live):
            break
        await asyncio.sleep(0.01)
    for (sid, _), events in got.items():
        assert [e.get("i") for e in events[:-1]] == list(range(25)) and events[-1] == {"turn": 1}, sid
    # half the clients drop by cancellation (the server task is cancelled), the rest disconnect cleanly
    for t in tasks[::2]:
        t.cancel()
    stop.set()
    await asyncio.gather(*tasks, return_exceptions=True)
    assert all(hub.subscribers(sid) == 0 for sid in live + ghosts)
    assert set(hub._channels) == set(live)  # ghosts left nothing; live keep only their replay log
    assert all(not ch.queues and not ch.busy for ch in hub._channels.values())
    for sid in live:
        hub.forget(sid)
    assert hub._channels == {}


async def test_sse_subscriber_closed_mid_stream_and_forget_while_subscribed():
    hub = EventHub()
    stop = asyncio.Event()

    async def gone() -> bool:
        return stop.is_set()

    gens = [hub.stream("x", None, gone, heartbeat_s=0.01) for _ in range(50)]
    hub.turn_started("x")
    firsts = [asyncio.create_task(g.__anext__()) for g in gens]
    await asyncio.sleep(0.01)
    hub.publish("x", "step", {"i": 0})
    await asyncio.gather(*firsts)
    hub.forget("x")  # chat reset while 50 streams are open: they keep their queues
    assert hub.subscribers("x") == 50
    hub.publish("x", "final", {})
    for g in gens:
        await g.aclose()  # client gone between two frames
    assert hub.subscribers("x") == 0
    hub.forget("x")
    assert hub._channels == {}
    stop.set()
