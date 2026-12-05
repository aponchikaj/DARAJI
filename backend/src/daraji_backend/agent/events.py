"""Live chat events for Server-Sent Events (AI-24): step start/done and the final reply of each turn.

In memory only, per chat session: a short replay log (ids are per-session stream indexes) plus one
asyncio.Queue per subscriber. Events carry the UI step dicts (Georgian labels, short results) and the
reply text; never tool arguments or merchant text. Polling GET /api/chat/{id}/steps keeps working.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field

MAX_LOG = 500  # replay window per session


@dataclass
class _Channel:
    log: list[dict] = field(default_factory=list)
    next_id: int = 0
    turn_start: int = 0  # first id of the current turn (replayed to a subscriber joining mid-turn)
    busy: bool = False
    queues: set[asyncio.Queue] = field(default_factory=set)


class EventHub:
    def __init__(self) -> None:
        self._channels: dict[str, _Channel] = {}

    def _ch(self, session_id: str) -> _Channel:
        ch = self._channels.get(session_id)
        if ch is None:
            ch = self._channels[session_id] = _Channel()
        return ch

    def turn_started(self, session_id: str) -> None:
        ch = self._ch(session_id)
        ch.turn_start, ch.busy = ch.next_id, True

    def publish(self, session_id: str, kind: str, data: dict) -> dict:
        ch = self._ch(session_id)
        event = {"id": ch.next_id, "event": kind, "data": data}
        ch.next_id += 1
        ch.log.append(event)
        del ch.log[:-MAX_LOG]
        if kind == "final":
            ch.busy = False
        for q in list(ch.queues):
            q.put_nowait(event)
        return event

    def log(self, session_id: str) -> list[dict]:
        ch = self._channels.get(session_id)
        return list(ch.log) if ch else []

    def forget(self, session_id: str) -> None:
        """Drop the replay log (chat reset, session expiry); live subscribers keep their queues."""
        ch = self._channels.get(session_id)
        if ch is not None and not ch.queues:
            self._channels.pop(session_id, None)
        elif ch is not None:
            ch.log.clear()

    def subscribers(self, session_id: str) -> int:
        ch = self._channels.get(session_id)
        return len(ch.queues) if ch else 0

    async def stream(
        self,
        session_id: str,
        since: int | None,
        is_disconnected: Callable[[], Awaitable[bool]],
        heartbeat_s: float = 15.0,
        idle_s: float = 300.0,
    ) -> AsyncIterator[str]:
        """SSE frames. since=None: replay the current turn if one is running, otherwise only new events."""
        ch = self._ch(session_id)
        q: asyncio.Queue = asyncio.Queue()
        start = since if since is not None else (ch.turn_start if ch.busy else ch.next_id)
        for e in ch.log:  # replay is put on the queue before subscribing: no gap and no duplicate
            if e["id"] >= start:
                q.put_nowait(e)
        ch.queues.add(q)
        idle = 0.0
        try:
            while not await is_disconnected():
                try:
                    e = await asyncio.wait_for(q.get(), heartbeat_s)
                except TimeoutError:
                    idle += heartbeat_s
                    if idle >= idle_s and not ch.busy:
                        return
                    yield ": ping\n\n"
                    continue
                idle = 0.0
                yield frame(e)
        finally:
            ch.queues.discard(q)
            # a subscriber to an unknown id, or one that outlived forget(), must not leave an empty channel behind
            if not ch.queues and not ch.log and not ch.busy and self._channels.get(session_id) is ch:
                self._channels.pop(session_id, None)


def frame(e: dict) -> str:
    return f"id: {e['id']}\nevent: {e['event']}\ndata: {json.dumps(e['data'], ensure_ascii=False, default=str)}\n\n"
