"""Query plans: the hot lookups use their index at realistic volume, and the check has teeth.

Seeds 3000 orders, 3000 photos and 6000 audit rows (deterministic), runs ANALYZE, then asserts EXPLAIN
shows the expected index. Each test then removes that index and asserts the plan falls back to a Seq Scan,
which proves the assertion would catch a lost index.
"""

from __future__ import annotations

import json
import time

import pytest
from psycopg import sql

from daraji_backend.contracts import OrderState as S
from daraji_backend.orchestrator.db import DB

N = 3000


@pytest.fixture
def big_db(pg_schema):
    d = DB(*pg_schema)
    c = d.conn
    c.execute(
        "INSERT INTO mandates (mandate_id, status, data) "
        "SELECT 'MND-' || i, 'active', jsonb_build_object('mandate_id', 'MND-' || i, 'status', 'active') "
        "FROM generate_series(1, %s) AS i",
        (N,),
    )
    c.execute(
        "INSERT INTO orders (order_id, mandate_id, state, pay_id, data) "
        "SELECT 'ORD-' || i, 'MND-' || i, st.s, 'pay-' || i, "
        "jsonb_build_object('order_id', 'ORD-' || i, 'mandate_id', 'MND-' || i, 'state', st.s, "
        "'pay_id', 'pay-' || i, 'total', 100) "
        "FROM generate_series(1, %s) AS i, "
        "LATERAL (SELECT CASE WHEN i %% 50 = 0 THEN 'HELD' ELSE 'CAPTURED' END AS s) AS st",
        (N,),
    )
    c.execute(
        "INSERT INTO photos (order_id, sha256, path) "
        "SELECT 'ORD-' || i, md5(i::text) || md5((i + 1)::text), '/p/' || i FROM generate_series(1, %s) AS i",
        (N,),
    )
    # the real append function, 6000 times in one statement: also proves it chains row after row
    c.execute(
        "SELECT count(*) FROM generate_series(0, %s - 1) AS i, "
        "LATERAL audit_append('ORD-' || (i %% %s + 1), 'seed', 'x', json_build_object('i', i)::text) AS a",
        (2 * N, N),
    )
    c.execute("ANALYZE")
    yield d
    d.close()


def explain(db: DB, query: str, args: tuple) -> str:
    return json.dumps(db.conn.execute(query, args).fetchone()[0])


CASES = [
    # (index, EXPLAIN query, args, why it is hot)
    ("orders_pay_id_key", "EXPLAIN (FORMAT JSON) SELECT data FROM orders WHERE pay_id = %s", ("pay-1234",)),
    (
        "audit_log_order_seq",
        "EXPLAIN (FORMAT JSON) SELECT seq FROM audit_log WHERE order_id = %s ORDER BY seq",
        ("ORD-77",),
    ),
    ("photos_sha", "EXPLAIN (FORMAT JSON) SELECT DISTINCT order_id FROM photos WHERE sha256 = %s", ("deadbeef",)),
    (
        "orders_mandate",
        "EXPLAIN (FORMAT JSON) SELECT data FROM orders WHERE mandate_id = %s ORDER BY order_id",
        ("MND-5",),
    ),
]


@pytest.mark.parametrize(("index", "query", "args"), CASES, ids=[c[0] for c in CASES])
def test_hot_query_uses_its_index_and_the_check_has_teeth(big_db, index, query, args):
    before = explain(big_db, query, args)
    assert index in before and "Seq Scan" not in before, before
    if index == "orders_pay_id_key":  # backs the UNIQUE constraint
        big_db.conn.execute("ALTER TABLE orders DROP CONSTRAINT orders_pay_id_key")
    else:
        big_db.conn.execute(sql.SQL("DROP INDEX {}.{}").format(sql.Identifier(big_db.schema), sql.Identifier(index)))
    big_db.conn.execute("ANALYZE")
    after = explain(big_db, query, args)
    assert "Seq Scan" in after, after


def test_ticker_state_filter_is_fast_at_volume(big_db):
    """The query list_orders() runs every 5 s (seed rows are minimal JSON, so time the SQL itself)."""
    t = time.perf_counter()
    rows = big_db.conn.execute(
        "SELECT data FROM orders WHERE state = ANY(%s) ORDER BY order_id", ([S.HELD.value],)
    ).fetchall()
    ms = (time.perf_counter() - t) * 1000
    assert len(rows) == N // 50
    assert ms < 50, f"state filter took {ms:.1f} ms on {N} orders"


def test_full_chain_verify_is_fast_at_volume(big_db):
    t = time.perf_counter()
    result = big_db.audit.verify_chain(full=True)
    ms = (time.perf_counter() - t) * 1000
    assert result == (True, None)
    assert ms < 1000, f"full verify of {2 * N} rows took {ms:.0f} ms"
