"""Benchmark: the whole T1 purchase flow, step by step, with the database behind a latency proxy.

Off by default (slow, timing-based). Run:
    BENCH=1 uv run pytest tests/test_bench_flow.py -s -q
Prints, per step, wall time and estimated DB round trips (time / RTT) at 0 ms and 50 ms RTT.
"""

from __future__ import annotations

import os
import time
from urllib.parse import urlparse

import pytest

from daraji_backend.contracts import OrderState as S
from scripts.latency_proxy import start_proxy
from tests.conftest import Harness

pytestmark = pytest.mark.skipif(os.environ.get("BENCH") != "1", reason="benchmark: set BENCH=1")

RTTS = [0.0, 50.0]


async def _flow(h: Harness) -> list[tuple[str, float]]:
    steps: list[tuple[str, float]] = []

    async def step(name, coro):
        t = time.perf_counter()
        out = await coro
        steps.append((name, (time.perf_counter() - t) * 1000))
        return out

    async def sync(name, fn):
        t = time.perf_counter()
        out = fn()
        steps.append((name, (time.perf_counter() - t) * 1000))
        return out

    async def _noop(v):
        return v

    mandate_id = await sync("mandate: propose + confirm", h.mandate)
    jwt = await sync("merchant: reserve + checkout (no DB)", lambda: h.checkout("merchant_a", "A-101"))
    order = await step("request_purchase -> PAYMENT_CREATED", h.service.request_purchase(mandate_id, jwt))
    assert order.state == S.PAYMENT_CREATED
    order = await step("pay (TBC callback) -> HELD", h.pay(order))
    assert order.state == S.HELD
    await step("tick (poll + merchant confirm)", h.service.tick())
    await step("demo deliver", h.service.demo_deliver(order.order_id))
    res = await step("photo upload -> verdict -> settle", h.photo(order.order_id, "ok"))
    assert res["order"]["state"] == "CAPTURED", res["order"]["state"]
    await step("GET order view", h.api.get(f"/api/orders/{order.order_id}"))
    await step("GET audit (poll)", h.api.get("/api/audit"))
    await step("GET evidence bundle", h.api.get(f"/api/orders/{order.order_id}/bundle"))
    await step("noop (harness overhead)", _noop(None))
    return steps


@pytest.mark.parametrize("rtt", RTTS, ids=[f"rtt{int(r)}ms" for r in RTTS])
async def test_t1_flow_benchmark(tmp_path, pg_schema, rtt):
    url, schema = pg_schema
    stop = None
    if rtt:
        u = urlparse(url)
        port, stop = start_proxy(u.hostname, u.port or 5432, rtt / 2)
        url = url.replace(f"{u.hostname}:{u.port}", f"127.0.0.1:{port}")
    h = Harness(tmp_path, url, schema)
    try:
        steps = await _flow(h)
    finally:
        await h.api.aclose()
        await h.tbc.aclose()
        h.service.db.close()
        if stop:
            stop()
    total = sum(ms for _, ms in steps)
    print(f"\n--- T1 flow, added DB RTT {rtt:g} ms ---")
    for name, ms in steps:
        trips = f"~{ms / rtt:5.1f} RT" if rtt else ""
        print(f"{name:<40} {ms:8.1f} ms {trips}")
    print(f"{'TOTAL':<40} {total:8.1f} ms {f'~{total / rtt:5.1f} RT' if rtt else ''}")
