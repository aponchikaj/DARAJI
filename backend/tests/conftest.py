"""Whole chain in one process: orchestrator + TBC emulator (ASGI) + merchants (core) + MockInspector."""

from __future__ import annotations

import os
import sys
import uuid
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from daraji_backend import config  # noqa: E402
from tests.dbguard import is_local_db  # noqa: E402

# Tests never read the developer's backend/.env or .env.local (real keys must not reach tests or other providers).
config.Settings.model_config["env_file"] = None
for _field, _value in config.Settings(_env_file=None).model_dump().items():
    setattr(config.settings, _field, _value)

TEST_DATABASE_URL = (
    os.environ.get("TEST_DATABASE_URL") or config.Settings(_env_file=None).DATABASE_URL
)  # local `supabase start`
if not is_local_db(TEST_DATABASE_URL) and os.environ.get("ALLOW_REMOTE_TEST_DB") != "1":
    raise pytest.UsageError(
        "TEST_DATABASE_URL is not local. Tests create and drop schemas; "
        "set ALLOW_REMOTE_TEST_DB=1 only for a throwaway database."
    )


@pytest.fixture(scope="session")
def _migrations_applied():
    """Every DB test needs supabase/migrations applied (daraji_admin.install_schema)."""
    import psycopg

    try:
        conn = psycopg.connect(TEST_DATABASE_URL, autocommit=True, connect_timeout=3)
    except psycopg.OperationalError as exc:
        pytest.skip(f"Postgres მიუწვდომელია ({TEST_DATABASE_URL}): {exc}")
    ok = conn.execute("SELECT to_regprocedure('daraji_admin.install_schema(text)') IS NOT NULL").fetchone()[0]
    conn.close()
    if not ok:
        pytest.exit("Local DB has no DARAJI migrations. Run `supabase db reset` from the repo root.", returncode=2)


@pytest.fixture
def pg_schema(_migrations_applied):
    """A separate schema per test, dropped afterwards. Without Postgres the test is skipped."""
    import psycopg

    try:
        admin = psycopg.connect(TEST_DATABASE_URL, autocommit=True, connect_timeout=3)
    except psycopg.OperationalError as exc:
        pytest.skip(f"Postgres მიუწვდომელია ({TEST_DATABASE_URL}): {exc}")
    name = f"t_{uuid.uuid4().hex[:12]}"
    yield TEST_DATABASE_URL, name
    # demo reset creates <name>_r<time> schemas: drop them too
    for (schema,) in admin.execute(
        "SELECT schema_name FROM information_schema.schemata WHERE schema_name = %s OR schema_name LIKE %s",
        (name, name + "\\_r%"),
    ).fetchall():
        admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
    admin.close()


@pytest.fixture(scope="session", autouse=True)
def _keys(tmp_path_factory):
    config.settings.KEY_DIR = str(tmp_path_factory.mktemp("keys"))
    from daraji_backend.ap2 import keys

    keys.private_key.cache_clear()
    keys.public_key.cache_clear()
    keys.ensure_all()


class Harness:
    def __init__(self, tmp_path: Path, db_url: str, db_schema: str):
        from daraji_backend.agent.inspector import MockInspector
        from daraji_backend.emulator.app import create_app as create_emulator
        from daraji_backend.merchants.core import MerchantCore
        from daraji_backend.orchestrator.app import build_service, create_app
        from daraji_backend.orchestrator.merchant_client import LocalMerchantClient

        s = config.Settings()
        s.DATABASE_URL, s.DB_SCHEMA = db_url, db_schema
        s.PHOTO_DIR = str(tmp_path / "photos")
        s.LLM_PROVIDER = "mock"
        s.PUBLIC_BASE_URL = "http://orchestrator"
        s.TBC_BASE_URL = "http://tbc"

        self.cores = {mid: MerchantCore(mid) for mid in ("merchant_a", "merchant_b", "merchant_c")}
        self.inspector = MockInspector()
        self.orch_app = None

        async def callback_sender(url: str, body: dict) -> None:
            path = url.replace(s.PUBLIC_BASE_URL, "")
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=self.orch_app), base_url=s.PUBLIC_BASE_URL
            ) as c:
                await c.post(path, json=body)

        self.emulator = create_emulator(callback_sender)
        self.service, _ = build_service(
            s,
            merchants={mid: LocalMerchantClient(c) for mid, c in self.cores.items()},
            tbc_transport=httpx.ASGITransport(app=self.emulator),
            inspector=self.inspector,
        )
        self.orch_app = create_app(self.service, None, run_background=False)
        self.api = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.orch_app), base_url=s.PUBLIC_BASE_URL)
        self.tbc = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.emulator), base_url="http://tbc")

    # --- steps the agent and the user take ---

    def mandate(self, max_amount: float = 300, require_cashback: bool = False) -> str:
        from daraji_backend.contracts import MandateTerms

        terms = MandateTerms(
            max_amount=max_amount,
            categories=["headphones", "accessories"],
            deadline=date.today() + timedelta(days=5),
            require_cashback=require_cashback,
        )
        m = self.service.propose_mandate(terms)
        return self.service.confirm_mandate(m.mandate_id).mandate_id

    def checkout(self, merchant_id: str, product_id: str) -> str:
        core = self.cores[merchant_id]
        r = core.reserve(product_id)
        assert r["ok"], r
        return core.create_checkout(r["reservation_id"])["checkout_jwt"]

    async def buy(self, product_id: str, merchant_id: str = "merchant_a", mandate_id: str | None = None):
        mandate_id = mandate_id or self.mandate()
        return await self.service.request_purchase(mandate_id, self.checkout(merchant_id, product_id))

    async def pay(self, order, *, decline: str | None = None, double_callback: bool = False):
        q = "?double_callback=true" if double_callback else ""
        if decline:
            r = await self.tbc.post(f"/checkout/{order.pay_id}/decline{q}", data={"code": decline})
        else:
            r = await self.tbc.post(f"/checkout/{order.pay_id}/pay{q}")
        assert r.status_code in (200, 303), r.text
        return self.service.db.get_order(order.order_id)

    async def held(self, product_id: str = "A-101", merchant_id: str = "merchant_a", mandate_id: str | None = None):
        order = await self.buy(product_id, merchant_id, mandate_id)
        assert order.state.value == "PAYMENT_CREATED", order.decision
        return await self.pay(order)

    async def tbc_status(self, pay_id: str) -> dict:
        return self.emulator.state.payments[pay_id]

    async def photo(self, order_id: str, marker: str, extra: bytes = b""):
        data = b"\xff\xd8\xff\xe0FAKEJPEG DARAJI:" + marker.encode() + extra
        r = await self.api.post(f"/api/orders/{order_id}/photos", files=[("files", ("p.jpg", data, "image/jpeg"))])
        assert r.status_code == 200, r.text
        return r.json()


@pytest.fixture
async def h(tmp_path, pg_schema):
    harness = Harness(tmp_path, *pg_schema)
    yield harness
    await harness.api.aclose()
    await harness.tbc.aclose()
    harness.service.db.close()
