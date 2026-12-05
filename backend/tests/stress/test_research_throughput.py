"""Throughput: product research and comparison over LocalMerchantClient, sequential and concurrent."""

from __future__ import annotations

import asyncio
import time
from datetime import date

from daraji_backend.orchestrator.research import research_product
from tests.stress._helpers import assert_chain, pct

N = 300
TODAY = date(2026, 12, 6)
TARGETS = [("merchant_a", "A-101"), ("merchant_b", "B-104"), ("merchant_c", "C-101"), ("merchant_a", "A-201")]


async def _bench(label: str, make) -> dict:
    seq: list[float] = []
    t0 = time.perf_counter()
    for i in range(N):
        s = time.perf_counter()
        await make(i)
        seq.append(time.perf_counter() - s)
    seq_wall = time.perf_counter() - t0
    conc: list[float] = []

    async def one(i: int):
        s = time.perf_counter()
        await make(i)
        conc.append(time.perf_counter() - s)

    t0 = time.perf_counter()
    await asyncio.gather(*(one(i) for i in range(N)))
    conc_wall = time.perf_counter() - t0
    out = {
        "seq_p50_ms": pct(seq, 50) * 1000,
        "seq_p95_ms": pct(seq, 95) * 1000,
        "seq_rps": N / seq_wall,
        "conc_p95_ms": pct(conc, 95) * 1000,
        "conc_rps": N / conc_wall,
    }
    print(
        f"\n[{label}] N={N} sequential: p50 {out['seq_p50_ms']:.1f} ms, p95 {out['seq_p95_ms']:.1f} ms, "
        f"{out['seq_rps']:.0f} req/s | concurrent: p95 {out['conc_p95_ms']:.0f} ms, {out['conc_rps']:.0f} req/s"
    )
    return out


async def _research(h, i: int) -> None:
    mid, pid = TARGETS[i % len(TARGETS)]
    res = await research_product(h.service, mid, pid, max_amount=300, today=TODAY)
    assert res.get("ok") is not False, res


async def test_research_and_compare_throughput(h):
    research = await _bench("research_product", lambda i: _research(h, i))
    queries = ["ყურსასმენი", "უსადენო ყურსასმენი შავი", "airpods", "case", ""]

    async def compare(i: int):
        res = await h.service.compare_products(queries[i % len(queries)], 300)
        assert isinstance(res["items"], list)

    comparison = await _bench("compare_products", compare)
    # generous bounds: in-process merchants, one local Postgres
    assert research["seq_p95_ms"] < 250 and comparison["seq_p95_ms"] < 100
    assert research["conc_p95_ms"] < 20_000 and comparison["conc_p95_ms"] < 10_000


async def test_research_stays_fast_with_a_large_audit_log(h):
    """Research scans the audit for liar signals (AI-85): its cost must not grow with the whole log."""
    with h.service.audit.lock:  # 10k filler rows through the same SQL audit_append the app uses
        h.service.audit.conn.execute(
            "SELECT audit_append(NULL, 'stress', 'filler', json_build_object('i', g)::text) "
            "FROM generate_series(1, 10000) g"
        )
    assert len(assert_chain(h)) >= 10_000
    lat: list[float] = []
    for i in range(40):
        t0 = time.perf_counter()
        await _research(h, i)
        lat.append(time.perf_counter() - t0)
    print(f"\n[research, 10k audit rows] p50 {pct(lat, 50) * 1000:.1f} ms, p95 {pct(lat, 95) * 1000:.1f} ms")
    # was ~37 ms p50 / ~69 ms p95 when every research read and parsed the whole 20k-row window
    assert pct(lat, 95) < 0.030, f"p95 {pct(lat, 95) * 1000:.0f} ms"
