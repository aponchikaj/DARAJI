"""Real-process stack for the e2e tests: run.sh (TBC emulator, 3 MCP merchants, orchestrator) as subprocesses.

Same idea as smoke.sh: own DB schema, own KEY_DIR/PHOTO_DIR (in a pytest tmp dir), LLM_PROVIDER=mock, and every
setting a developer .env.local could flip (cloud photos, sandbox, classifier, tracing) pinned in the env.
"""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import time
import uuid
from datetime import date, timedelta
from pathlib import Path

import httpx

BACKEND = Path(__file__).resolve().parents[2]
PORTS = (8000, 8101, 8102, 8103, 8200)
API = "http://127.0.0.1:8000"
TBC = "http://127.0.0.1:8200"


def port_open(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def busy_ports() -> list[int]:
    return [p for p in PORTS if port_open(p)]


class Stack:
    def __init__(self, tmp: Path, db_url: str, **env: str):
        self.tmp, self.db_url = tmp, db_url
        self.schema = f"e2e_{uuid.uuid4().hex[:10]}"
        self.env = {
            **os.environ,
            "DATABASE_URL": db_url,
            "DB_SCHEMA": self.schema,
            "KEY_DIR": str(tmp / "keys"),
            "PHOTO_DIR": str(tmp / "photos"),
            "LLM_PROVIDER": "mock",
            "PAYMENT_MODE": "emulator",
            "TBC_BASE_URL": "http://localhost:8200",
            "TBC_POLL_INTERVAL_SECONDS": "1",
            "PHOTO_STORE": "local",
            "INJECTION_CLASSIFIER": "false",
            "SEARCH_MODE": "lexical",
            "OTEL_EXPORTER_OTLP_ENDPOINT": "",
            "DEMO_RESET_ENABLED": "true",
            "PAYMENTS_ENABLED": "true",
            "MERCHANT_A_MCP_URL": "http://localhost:8101/mcp",
            "MERCHANT_B_MCP_URL": "http://localhost:8102/mcp",
            "MERCHANT_C_MCP_URL": "http://localhost:8103/mcp",
            "AUDIT_CHECKPOINT_EVERY_S": "1",
            "CHAT_RATE_PER_SESSION": "3",
            "CHAT_RATE_PER_IP": "30",
            "ADMIN_TOKEN": "",
            **env,
        }
        self.proc: subprocess.Popen | None = None
        self.children: list[int] = []
        self.log = tmp / f"servers-{self.schema}.log"
        self.api = httpx.Client(base_url=API, timeout=20)
        self.tbc = httpx.Client(base_url=TBC, timeout=10)

    # --- lifecycle ---
    def start(self, timeout: float = 30) -> Stack:
        self.proc = subprocess.Popen(
            ["./run.sh"],
            cwd=BACKEND,
            env=self.env,
            stdout=self.log.open("ab"),
            stderr=subprocess.STDOUT,
            start_new_session=True,  # own process group: teardown kills everything run.sh started
        )
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"run.sh exited early ({self.proc.returncode}); log: {self.log}")
            if all(port_open(p) for p in PORTS):
                try:
                    if self.api.get("/api/health").status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
            time.sleep(0.3)
        else:
            self.stop()
            raise RuntimeError(f"stack did not come up in {timeout}s; log: {self.log}")
        time.sleep(0.5)  # MCP session managers settle
        self.children = _children(self.proc.pid)
        return self

    def stop(self) -> list[str]:
        """Stop run.sh and its children. Returns problems (ports still open, processes alive)."""
        if not self.proc:
            return []
        problems: list[str] = []
        try:
            os.killpg(self.proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            problems.append("run.sh ignored SIGTERM for 10 s")
            os.killpg(self.proc.pid, signal.SIGKILL)
            self.proc.wait(5)
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline and (busy_ports() or _alive(self.children)):
            time.sleep(0.2)
        if busy_ports():
            problems.append(f"ports still open after stop: {busy_ports()}")
        if alive := _alive(self.children):
            problems.append(f"server processes still alive after stop: {alive}")
            for pid in alive:
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        self.proc = None
        return problems

    def drop_schemas(self) -> None:
        import psycopg

        with psycopg.connect(self.db_url, autocommit=True, connect_timeout=5) as c:
            rows = c.execute(
                "SELECT schema_name FROM information_schema.schemata WHERE schema_name = %s OR schema_name LIKE %s",
                (self.schema, self.schema + "\\_r%"),
            ).fetchall()
            for (name,) in rows:
                c.execute(f'DROP SCHEMA IF EXISTS "{name}" CASCADE')

    def close(self) -> None:
        self.api.close()
        self.tbc.close()

    # --- user steps ---
    def mandate(self, max_amount: float = 300, headers: dict | None = None) -> str:
        deadline = (date.today() + timedelta(days=5)).isoformat()
        r = self.api.post("/api/mandates", json={"max_amount": max_amount, "deadline": deadline})
        r.raise_for_status()
        mid = r.json()["mandate_id"]
        r = self.api.post(f"/api/mandates/{mid}/confirm", json={})
        r.raise_for_status()
        return mid

    def buy(self, merchant_id: str, product_id: str, mandate_id: str | None = None) -> httpx.Response:
        body = {"mandate_id": mandate_id or self.mandate(), "merchant_id": merchant_id, "product_id": product_id}
        return self.api.post("/api/purchase", json=body)

    def pay(self, pay_id: str, outcome: str = "pay", order_id: str | None = None, want: str | None = None) -> None:
        """Press the emulator's pay/decline button, then wait for the callback to move the order."""
        self.tbc.post(f"/checkout/{pay_id}/{outcome}")
        if order_id and want:
            self.wait_state(order_id, want)
        else:
            time.sleep(1.5)

    def wait_state(self, order_id: str, want: str, timeout: float = 10) -> dict:
        deadline = time.monotonic() + timeout
        while True:
            o = self.api.get(f"/api/orders/{order_id}").json()
            if o.get("state") == want or time.monotonic() > deadline:
                return o
            time.sleep(0.25)

    def photo(self, order_id: str, name: str) -> httpx.Response:
        data = (BACKEND / "demo_assets" / name).read_bytes()
        return self.api.post(f"/api/orders/{order_id}/photos", files=[("files", (name, data, "image/jpeg"))])

    def audit(self) -> dict:
        return self.api.get("/api/audit", params={"full": "true"}).json()

    def holds(self) -> int:
        return sum(1 for e in self.audit()["entries"] if e["action"] == "tbc_create")


def _children(pid: int) -> list[int]:
    out = subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True).stdout
    return [int(x) for x in out.split()]


def _alive(pids: list[int]) -> list[int]:
    alive = []
    for pid in pids:
        try:
            os.kill(pid, 0)
            alive.append(pid)
        except ProcessLookupError:
            pass
        except PermissionError:  # reused by another user's process: not ours
            pass
    return alive
