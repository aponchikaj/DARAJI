"""Time the real write path (save order + audit entry in one transaction) and the polling reads.

Run: uv run python -m scripts.db_bench            (uses DATABASE_URL from backend/.env.local)
     uv run python -m scripts.db_bench --rtt-ms 50  (local DB behind a 50 ms RTT proxy: simulates hosted)
Creates schema bench_<hex>, drops it at the end. Prints p50/p95 in ms.
"""

from __future__ import annotations

import argparse
import statistics
import time
import uuid
from datetime import UTC, date, datetime

from psycopg import sql

from daraji_backend.config import settings
from daraji_backend.contracts import CheckoutClaims, CheckoutItem, MandateTerms, OpenMandate, Order
from daraji_backend.contracts import OrderState as S
from daraji_backend.orchestrator.db import DB
from scripts.check_db import redact
from scripts.latency_proxy import start_proxy

N = 30


def timed(fn) -> list[float]:
    out = []
    for _ in range(N):
        t = time.perf_counter()
        fn()
        out.append((time.perf_counter() - t) * 1000)
    return out


def report(name: str, ms: list[float]) -> None:
    p95 = sorted(ms)[int(len(ms) * 0.95) - 1]
    print(f"{name:<34} p50 {statistics.median(ms):7.1f} ms   p95 {p95:7.1f} ms")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rtt-ms", type=float, default=0, help="add this round-trip latency with a local proxy")
    rtt = ap.parse_args().rtt_ms
    url, stop = settings.DATABASE_URL, None
    if rtt:
        from urllib.parse import urlparse

        u = urlparse(url)
        port, stop = start_proxy(u.hostname, u.port or 5432, rtt / 2)
        url = url.replace(f"{u.hostname}:{u.port}", f"127.0.0.1:{port}")
    schema = f"bench_{uuid.uuid4().hex[:8]}"
    print(f"{redact(url)}  schema {schema}  added RTT {rtt:g} ms")
    db = DB(url, schema)
    now = datetime.now(UTC)
    try:
        db.save_mandate(
            OpenMandate(
                mandate_id="MND-1",
                status="active",
                created_at=now,
                terms=MandateTerms(max_amount=300, deadline=date(2026, 12, 11)),
            )
        )
        claims = CheckoutClaims(
            checkout_id="CO-1",
            merchant_id="merchant_a",
            reservation_id="R-1",
            total=129.0,
            delivery_by=date(2026, 12, 7),
            items=[CheckoutItem(product_id="A-101", name="x", category="headphones", unit_price=129.0)],
        )
        order = Order(
            order_id="ORD-1",
            mandate_id="MND-1",
            state=S.HELD,
            merchant_id="merchant_a",
            checkout_id="CO-1",
            checkout_jwt="jwt",
            checkout=claims,
            total=129.0,
            created_at=now,
            updated_at=now,
        )
        db.save_order(order)

        def write():
            with db.transaction():  # D04
                db.save_order(order)
                db.audit.append("ORD-1", "bench", "state", {"to": "HELD"})

        report("write: save_order + audit (1 tx)", timed(write))
        report("read: get_order", timed(lambda: db.get_order("ORD-1")))
        report("read: list_orders(HELD) (ticker)", timed(lambda: db.list_orders({S.HELD})))
        report("poll: verify_chain() incremental", timed(db.audit.verify_chain))
        report("poll: entries(after_seq=last)", timed(lambda: db.audit.entries(after_seq=N)))
    finally:
        db.conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
        db.close()
        if stop:
            stop()


if __name__ == "__main__":
    main()
