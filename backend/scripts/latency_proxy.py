"""TCP proxy that adds a fixed delay in each direction: simulates a far-away database (e.g. hosted Supabase).

Used by scripts/db_bench.py (--rtt-ms) and tests/test_db_roundtrips.py to count round trips:
operation time / RTT ~= number of round trips, which is what hosted latency multiplies.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter, delay: float) -> None:
    queue: asyncio.Queue[tuple[float, bytes]] = asyncio.Queue()
    loop = asyncio.get_running_loop()

    async def sender() -> None:
        while True:
            due, chunk = await queue.get()
            if not chunk:
                break
            wait = due - loop.time()
            if wait > 0:
                await asyncio.sleep(wait)
            writer.write(chunk)
            await writer.drain()
        writer.close()

    task = asyncio.create_task(sender())
    try:
        while chunk := await reader.read(65536):
            queue.put_nowait((loop.time() + delay, chunk))  # every chunk arrives `delay` later, order kept
    finally:
        queue.put_nowait((0.0, b""))
        await task


def start_proxy(target_host: str, target_port: int, one_way_ms: float) -> tuple[int, Callable[[], None]]:
    """Start the proxy in a background thread. Returns (local port, stop function)."""
    delay = one_way_ms / 1000
    ready = threading.Event()
    state: dict = {}

    async def handle(client_r: asyncio.StreamReader, client_w: asyncio.StreamWriter) -> None:
        server_r, server_w = await asyncio.open_connection(target_host, target_port)
        await asyncio.gather(_pipe(client_r, server_w, delay), _pipe(server_r, client_w, delay), return_exceptions=True)

    async def main() -> None:
        server = await asyncio.start_server(handle, "127.0.0.1", 0)
        state["port"] = server.sockets[0].getsockname()[1]
        state["stop"] = asyncio.Event()
        state["loop"] = asyncio.get_running_loop()
        ready.set()
        async with server:
            await state["stop"].wait()

    thread = threading.Thread(target=lambda: asyncio.run(main()), daemon=True)
    thread.start()
    ready.wait(5)

    def stop() -> None:
        state["loop"].call_soon_threadsafe(state["stop"].set)
        thread.join(2)

    return state["port"], stop
