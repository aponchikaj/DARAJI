"""llm_calls query plans and timings at volume (the cost card and /api/llm/usage).

Seeds 20000 llm_calls rows spread over 30 days across 200 sessions and 200 orders, runs ANALYZE, then
checks the per-session and per-order sums use their partial indexes and that the 24 h usage aggregate is
fast enough for the audit page poll. llm_calls has no created_at index: measured 2.9 ms without and 3.2 ms
with one at this volume, so the time bound below guards it instead of an index.
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime, timedelta

import pytest

from daraji_backend.orchestrator.db import DB

N = 20_000


@pytest.fixture
def usage_db(pg_schema):
    d = DB(*pg_schema)
    d.conn.execute(
        "INSERT INTO llm_calls (created_at, provider, model, kind, purpose, session_id, order_id, tokens_in, "
        "tokens_out, latency_ms, ok, cost_usd) "
        "SELECT now() - (i * interval '130 seconds'), 'gemini', 'm', 'chat', 'shopper', "
        "'web-' || (i %% 200), CASE WHEN i %% 3 = 0 THEN 'ORD-' || (i %% 200) END, 100, 20, 300 + i %% 500, "
        "true, 0.0001 FROM generate_series(1, %s) AS i",
        (N,),
    )
    d.conn.execute("ANALYZE llm_calls")
    yield d
    d.close()


def plan(db: DB, query: str, args: tuple) -> str:
    return json.dumps(db.conn.execute("EXPLAIN (FORMAT JSON) " + query, args).fetchone()[0])


def test_session_and_order_sums_use_their_index(usage_db):
    s = plan(usage_db, "SELECT coalesce(sum(cost_usd),0) FROM llm_calls WHERE session_id=%s", ("web-7",))
    o = plan(usage_db, "SELECT count(*) FROM llm_calls WHERE order_id=%s", ("ORD-9",))
    assert "llm_calls_session" in s and "Seq Scan" not in s, s
    assert "llm_calls_order" in o and "Seq Scan" not in o, o


def test_session_usage_and_cost_are_fast(usage_db):
    t = time.perf_counter()
    for i in range(20):
        usage_db.session_usage(f"web-{i}")
        usage_db.llm_cost(f"ORD-{i}")
    ms = (time.perf_counter() - t) * 1000 / 20
    assert ms < 20, f"session_usage + llm_cost took {ms:.1f} ms per pair at {N} rows"


def test_usage_aggregate_over_24h_is_fast(usage_db):
    since = datetime.now(UTC) - timedelta(hours=24)
    t = time.perf_counter()
    by = usage_db.llm_usage(since)
    ms = (time.perf_counter() - t) * 1000
    assert by and by[0]["calls"] == pytest.approx(24 * 3600 / 130, abs=2)
    assert ms < 100, f"llm_usage(24h) took {ms:.1f} ms at {N} rows"


def test_closed_db_never_reconnects(pg_schema):
    """A late caller after close() must not reopen the connection (and recreate a dropped schema)."""
    import psycopg

    url, schema = pg_schema
    d = DB(url, schema)
    d.close()
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(f'DROP SCHEMA "{schema}" CASCADE')
        with pytest.raises(psycopg.OperationalError):
            d.get_order("ORD-1")
        gone = admin.execute("SELECT 1 FROM information_schema.schemata WHERE schema_name=%s", (schema,)).fetchone()
    assert gone is None
