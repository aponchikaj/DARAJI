"""Check the database connection without printing secrets.

Run: uv run python -m scripts.check_db
"""

from __future__ import annotations

import re
import sys
import time

from daraji_backend.config import settings
from daraji_backend.orchestrator.pg import connect

_PASSWORD = re.compile(r"^(\w+://[^:/@]+):[^@]*@")


def redact(url: str) -> str:
    return _PASSWORD.sub(r"\1:***@", url)


def main() -> int:
    url = settings.DATABASE_URL
    print(f"DATABASE_URL = {redact(url)}  schema = {settings.DB_SCHEMA}")
    t0 = time.perf_counter()
    try:
        conn = connect(url, settings.DB_SCHEMA)
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL connect: {type(exc).__name__}: {exc}")
        return 1
    connect_ms = (time.perf_counter() - t0) * 1000
    t1 = time.perf_counter()
    for _ in range(10):
        conn.execute("SELECT 1").fetchone()
    rtt_ms = (time.perf_counter() - t1) * 100  # average of 10, in ms
    version = conn.execute("SHOW server_version").fetchone()[0]
    migrated = conn.execute("SELECT to_regnamespace('daraji_admin') IS NOT NULL").fetchone()[0]
    conn.close()
    print(f"OK  postgres {version}  connect {connect_ms:.0f} ms  round trip {rtt_ms:.1f} ms  migrations: {migrated}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
