"""D08: demo reset builds a complete, locked-down schema and keeps the old audit chain."""

from __future__ import annotations

from psycopg import sql

from daraji_backend.contracts import OrderState as S


def _steps(conn, schema: str) -> list[int]:
    rows = conn.execute(
        "SELECT step_no FROM daraji_admin.installed_steps WHERE schema_name = %s ORDER BY step_no", (schema,)
    ).fetchall()
    return [r[0] for r in rows]


def _old_chain(conn, schema: str) -> list[tuple[str, str]]:
    query = sql.SQL("SELECT action, hash FROM {}.audit_log ORDER BY seq").format(sql.Identifier(schema))
    return conn.execute(query).fetchall()


async def test_reset_schema_gets_every_step(h):
    old = h.service.db.schema
    result = await h.service.demo_reset()
    new = h.service.db.schema
    assert new == result["schema"] and new.startswith(f"{old}_r")
    conn = h.service.db.conn
    assert _steps(conn, new) == _steps(conn, old)
    rls = conn.execute(
        "SELECT bool_and(relrowsecurity) FROM pg_class WHERE relnamespace = %s::regnamespace AND relkind = 'r'",
        (new,),
    ).fetchone()[0]
    assert rls is True


async def test_reset_keeps_old_audit_and_links_chains(h):
    order = await h.held()
    old = h.service.db.schema
    before = len(h.service.audit.entries(limit=10_000))
    result = await h.service.demo_reset()
    old_rows = _old_chain(h.service.db.conn, old)
    assert len(old_rows) > before  # nothing deleted; release + demo_reset_to were appended
    assert old_rows[-1][0] == "demo_reset_to"
    assert order.order_id in result["released_holds"]
    first = h.service.audit.entries(limit=1)[0]
    assert first["action"] == "demo_reset"
    assert first["detail"]["previous_schema"] == old
    assert first["detail"]["previous_last_hash"] == old_rows[-1][1]
    assert h.service.audit.verify_chain() == (True, None)
    assert h.service.db.get_order(order.order_id) is None  # new schema starts empty


async def test_same_scenario_twice_gives_same_result(h):
    first = await h.held()
    await h.service.demo_reset()
    second = await h.held()
    assert first.state == second.state == S.HELD
    assert first.total == second.total and first.merchant_id == second.merchant_id
    assert second.order_id == first.order_id  # fresh sequences in the new schema
