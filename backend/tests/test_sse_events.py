"""AI-24: the Shopper publishes step / final events; the SSE generator streams them (tested directly:
httpx's ASGI transport buffers whole responses, so only the 503 path goes through HTTP)."""

from __future__ import annotations

import asyncio
import json
from datetime import date, timedelta
from types import SimpleNamespace as NS

from daraji_backend.agent.events import EventHub, frame
from daraji_backend.agent.shopper import Shopper
from tests.test_shopper import ScriptedLLM, msg, tool


def parse(f: str) -> tuple[str, int, dict]:
    lines = dict(line.split(": ", 1) for line in f.strip().splitlines())
    return lines["event"], int(lines["id"]), json.loads(lines["data"])


def script():
    deadline = (date.today() + timedelta(days=5)).isoformat()
    return [
        msg(
            tool(
                "propose_mandate",
                max_amount=300,
                categories=["headphones"],
                deadline=deadline,
                require_cashback=False,
                description_ka="ყურსასმენი",
            )
        ),
        msg(NS(type="text", text="მზადაა, დაადასტურე."), stop="end_turn"),
    ]


async def never():
    return False


async def test_turn_publishes_step_running_done_and_final(h):
    shopper = Shopper(h.service, ScriptedLLM(script()))
    await shopper.chat("s1", "ყურსასმენი მინდა 300 ლარამდე")
    log = shopper.event_hub.log("s1")
    assert [(e["event"], e["data"].get("status")) for e in log] == [
        ("step", "running"),
        ("step", "done"),
        ("final", None),
    ]
    assert [e["id"] for e in log] == [0, 1, 2]
    assert log[0]["data"]["tool"] == "propose_mandate" and log[1]["data"]["result_ka"]
    assert log[2]["data"] == {"turn": 1, "reply": "მზადაა, დაადასტურე.", "error": False}
    assert "input" not in json.dumps(log)  # no tool arguments in events


async def test_stream_delivers_live_events_to_a_waiting_subscriber(h):
    shopper = Shopper(h.service, ScriptedLLM(script()))
    frames: list[str] = []

    async def consume():
        async for f in shopper.event_hub.stream("s1", None, never, heartbeat_s=0.05):
            frames.append(f)
            if f.startswith("id:") and parse(f)[0] == "final":
                return

    task = asyncio.create_task(consume())
    await asyncio.sleep(0.01)  # subscribed before the turn starts
    await shopper.chat("s1", "ყურსასმენი მინდა 300 ლარამდე")
    await asyncio.wait_for(task, 2)
    events = [parse(f) for f in frames if f.startswith("id:")]
    assert [e[0] for e in events] == ["step", "step", "final"]
    assert events[0][2]["status"] == "running" and events[1][2]["status"] == "done"
    assert shopper.event_hub.subscribers("s1") == 0  # unsubscribed when the generator closed


async def test_since_replays_from_that_id():
    hub = EventHub()
    hub.turn_started("x")
    for i in range(4):
        hub.publish("x", "step", {"i": i})
    got = []
    async for f in hub.stream("x", 2, never, heartbeat_s=0.01):
        got.append(f)
        if len(got) == 2:
            break
    assert [parse(f)[1] for f in got] == [2, 3]


async def test_joining_mid_turn_replays_the_current_turn_only():
    hub = EventHub()
    hub.turn_started("x")
    hub.publish("x", "step", {"turn": 1})
    hub.publish("x", "final", {"turn": 1})
    hub.turn_started("x")
    hub.publish("x", "step", {"turn": 2})
    agen = hub.stream("x", None, never, heartbeat_s=0.01)
    assert parse(await agen.__anext__())[2] == {"turn": 2}
    await agen.aclose()


async def test_heartbeat_idle_close_and_disconnect():
    hub = EventHub()
    pings = [f async for f in hub.stream("idle", None, never, heartbeat_s=0.01, idle_s=0.03)]
    assert pings and all(p == ": ping\n\n" for p in pings)

    async def gone():
        return True

    assert [f async for f in hub.stream("x", None, gone, heartbeat_s=0.01)] == []


def test_frame_format():
    assert frame({"id": 3, "event": "final", "data": {"reply": "კი"}}) == (
        'id: 3\nevent: final\ndata: {"reply": "კი"}\n\n'
    )


async def test_reset_forgets_the_log(h):
    shopper = Shopper(h.service, ScriptedLLM(script()))
    await shopper.chat("s1", "x")
    assert shopper.reset("s1") and shopper.event_hub.log("s1") == []


async def test_events_endpoint_503_without_agent(h):
    r = await h.api.get("/api/chat/s1/events")
    assert r.status_code == 503  # LLM_PROVIDER=mock in the harness: no Shopper
