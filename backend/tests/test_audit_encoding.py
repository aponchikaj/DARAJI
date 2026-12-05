"""The database (SQL audit_append) and Python (_entry_hash) must hash exactly the same bytes.

If they ever differ, every new audit row looks tampered. These tests push hostile strings through the real
write path and recompute each stored hash in Python.
"""

from __future__ import annotations

import random

import pytest

from daraji_backend.audit.log import _entry_hash
from daraji_backend.orchestrator.db import DB

NASTY = [
    "",
    "ORD-1",
    'ბ"\\/\n\r\t\b\f',
    "".join(chr(c) for c in range(1, 32)),
    "\x7f  ",
    "😀 ყურსასმენი აქციაზე",
    "<script>alert(1)</script>",
    "it's; DROP TABLE audit_log; --",
    "a" * 5000,
]


def _random_strings(n: int) -> list[str]:
    rng = random.Random(42)  # deterministic
    pools = [(1, 0x7F), (0x80, 0x7FF), (0x10A0, 0x10FF), (0x1F300, 0x1F64F)]
    out = []
    for _ in range(n):
        lo, hi = rng.choice(pools)
        out.append("".join(chr(rng.randint(lo, hi)) for _ in range(rng.randint(0, 30))))
    return out


@pytest.fixture
def db(pg_schema):
    d = DB(*pg_schema)
    yield d
    d.close()


def _assert_rows_hash_in_python(db: DB) -> None:
    for e in db.audit.entries(limit=100_000):
        raw = db.conn.execute("SELECT ts, detail FROM audit_log WHERE seq = %s", (e["seq"],)).fetchone()
        assert _entry_hash(e["prev_hash"], raw[0], e["order_id"], e["actor"], e["action"], raw[1]) == e["hash"]


@pytest.mark.parametrize("text", NASTY, ids=[f"nasty{i}" for i in range(len(NASTY))])
def test_hostile_text_hashes_the_same_in_sql_and_python(db, text):
    db.audit.append(text or None, text or "actor", text, {"reason_ka": text, "nested": [text, {"k": text}]})
    _assert_rows_hash_in_python(db)
    assert db.audit.verify_chain(full=True) == (True, None)


def test_500_random_unicode_entries_keep_one_valid_chain(db):
    for i, s in enumerate(_random_strings(500)):
        db.audit.append(None if i % 5 == 0 else f"ORD-{i}", s or "x", s, {"s": s, "n": i, "f": i / 7})
    _assert_rows_hash_in_python(db)
    assert db.audit.verify_chain(full=True) == (True, None)


def test_returned_entry_matches_stored_row(db):
    e = db.audit.append("ORD-9", "policy", "decision", {"outcome": "DENY", "failed": ["P5", "P8"]})
    stored = db.audit.entries("ORD-9")[0]
    assert {k: e[k] for k in ("seq", "ts", "prev_hash", "hash", "detail")} == {
        k: stored[k] for k in ("seq", "ts", "prev_hash", "hash", "detail")
    }
