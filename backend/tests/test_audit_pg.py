"""B13: audit log on Postgres."""

from __future__ import annotations

import threading

import psycopg
import pytest

from daraji_backend.audit.log import AuditLog
from daraji_backend.orchestrator.pg import connect


@pytest.fixture
def log(pg_schema):
    url, schema = pg_schema
    conn = connect(url, schema)
    yield AuditLog(conn, threading.RLock())
    conn.close()


def test_chain_valid_after_appends(log):
    for i in range(5):
        e = log.append("ORD-1", "policy", "rule_failed", {"rule": f"P{i}", "ქართული": "ტექსტი"})
    assert e["seq"] == 5
    assert log.verify_chain() == (True, None)
    entries = log.entries()
    assert [x["prev_hash"] for x in entries[1:]] == [x["hash"] for x in entries[:-1]]
    assert entries[0]["detail"]["ქართული"] == "ტექსტი"


def test_filter_by_order(log):
    log.append("ORD-1", "a", "x")
    log.append("ORD-2", "a", "y")
    log.append(None, "a", "z")
    assert [e["action"] for e in log.entries("ORD-2")] == ["y"]
    assert len(log.entries()) == 3


@pytest.mark.parametrize(
    "sql", ["UPDATE audit_log SET actor='evil' WHERE seq=1", "DELETE FROM audit_log WHERE seq=1", "TRUNCATE audit_log"]
)
def test_append_only(log, sql):
    log.append("ORD-1", "policy", "x")
    with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
        log.conn.execute(sql)
    assert len(log.entries()) == 1


def test_tampering_detected_even_without_trigger(log):
    for i in range(3):
        log.append("ORD-1", "policy", "x", {"i": i})
    log.conn.execute("ALTER TABLE audit_log DISABLE TRIGGER audit_no_update")  # an attacker disabled the trigger
    log.conn.execute("""UPDATE audit_log SET detail='{"i": 9}' WHERE seq=2""")
    assert log.verify_chain() == (False, 2)


def test_deleted_row_breaks_chain(log):
    for i in range(3):
        log.append("ORD-1", "policy", "x", {"i": i})
    log.conn.execute("ALTER TABLE audit_log DISABLE TRIGGER audit_no_update")
    log.conn.execute("DELETE FROM audit_log WHERE seq=2")
    assert log.verify_chain() == (False, 3)


def test_concurrent_writers_keep_chain(pg_schema):
    """Four separate connections ("processes") write at once: the chain must not fork."""
    url, schema = pg_schema
    AuditLog(connect(url, schema), threading.RLock())  # create the table
    errors = []

    def writer(n):
        try:
            log = AuditLog(connect(url, schema), threading.RLock())
            for i in range(25):
                log.append(f"ORD-{n}", "w", "x", {"i": i})
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=writer, args=(n,)) for n in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors
    check = AuditLog(connect(url, schema), threading.RLock())
    assert len(check.entries(limit=1000)) == 100
    assert check.verify_chain() == (True, None)


def test_schema_idempotent(pg_schema):
    url, schema = pg_schema
    conn = connect(url, schema)
    AuditLog(conn, threading.RLock()).append(None, "a", "x")
    log2 = AuditLog(conn, threading.RLock())  # second start on the same database
    assert len(log2.entries()) == 1 and log2.verify_chain()[0]


def test_bad_schema_name_rejected(pg_schema):
    url, _ = pg_schema
    with pytest.raises(ValueError):
        connect(url, 'x"; DROP TABLE audit_log; --')


def test_insert_with_wrong_prev_hash_is_refused_by_database(log):
    log.append("ORD-1", "policy", "x")
    with pytest.raises(psycopg.errors.CheckViolation, match="does not link"):
        log.conn.execute(
            "INSERT INTO audit_log (ts, order_id, actor, action, detail, prev_hash, hash) "
            "VALUES ('t', 'ORD-1', 'attacker', 'forged', '{}', %s, %s)",
            ("0" * 64, "f" * 64),
        )
    assert len(log.entries()) == 1 and log.verify_chain() == (True, None)


def test_first_entry_must_start_from_genesis(log):
    with pytest.raises(psycopg.errors.CheckViolation):
        log.conn.execute(
            "INSERT INTO audit_log (ts, order_id, actor, action, detail, prev_hash, hash) "
            "VALUES ('t', NULL, 'a', 'x', '{}', %s, %s)",
            ("1" * 64, "2" * 64),
        )


def _schema(log) -> str:
    return log.conn.execute("SELECT current_schema()").fetchone()[0]


def test_incremental_verify_reads_only_new_rows(log):
    for i in range(5):
        log.append("ORD-1", "policy", "x", {"i": i})
    assert log.verify_chain() == (True, None)
    log.append("ORD-1", "policy", "x", {"i": 5})
    assert log.verify_chain() == (True, None)
    assert log._verified[_schema(log)][0] == 6


def test_full_verify_still_finds_old_tampering(log):
    for i in range(3):
        log.append("ORD-1", "policy", "x", {"i": i})
    assert log.verify_chain() == (True, None)
    log.conn.execute("ALTER TABLE audit_log DISABLE TRIGGER audit_no_update")
    log.conn.execute("""UPDATE audit_log SET detail='{"i": 9}' WHERE seq=2""")
    assert log.verify_chain(full=True) == (False, 2)


def test_entries_after_seq(log):
    for i in range(4):
        log.append("ORD-1", "policy", "x", {"i": i})
    assert [e["seq"] for e in log.entries(after_seq=2)] == [3, 4]
