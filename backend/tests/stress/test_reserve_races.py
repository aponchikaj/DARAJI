"""Merchant stock under concurrent reserve/release/expiry: never oversold, never negative, restored exactly."""

from __future__ import annotations

import asyncio
import random
import time
from types import SimpleNamespace as NS

import pytest

from daraji_backend.ap2 import mandates
from daraji_backend.merchants import core as core_mod
from daraji_backend.merchants.core import MerchantCore
from daraji_backend.orchestrator.merchant_client import LocalMerchantClient


@pytest.fixture
def clock(monkeypatch):
    """Merchant reservations see this clock; JWTs keep the real time."""
    now = [1_000_000.0]
    monkeypatch.setattr(core_mod, "time", NS(time=lambda: now[0], strftime=time.strftime, localtime=time.localtime))
    return now


def _receipt() -> str:
    return mandates.sign("payments", {"type": "receipt"}, ttl_seconds=600)


def _ledger(core: MerchantCore, pid: str) -> tuple[int, int, int]:
    """(stock on shelf, units in active reservations, units sold)."""
    active = sum(r["qty"] for r in core.reservations.values() if r["product_id"] == pid and r["status"] == "active")
    sold = sum(r["qty"] for r in core.reservations.values() if r["product_id"] == pid and r["status"] == "ordered")
    return core.catalog[pid]["real_stock"], active, sold


async def test_many_tasks_reserve_the_last_units(clock):
    core = MerchantCore("merchant_a")
    client = LocalMerchantClient(core)
    stock = core.catalog["A-102"]["real_stock"]  # 3
    rng = random.Random(11)

    async def one():
        await asyncio.sleep(rng.random() / 1000)
        return await client.call("reserve", {"product_id": "A-102"})

    results = await asyncio.gather(*(one() for _ in range(200)))
    ok = [r for r in results if r.get("ok")]
    assert len(ok) == stock
    assert all(r["error"] == "OUT_OF_STOCK" for r in results if not r.get("ok"))
    assert core.catalog["A-102"]["real_stock"] == 0
    # release half concurrently (with duplicate releases), let the rest lapse: stock comes back exactly
    rids = [r["reservation_id"] for r in ok]
    releases = [client.call("release_reservation", {"reservation_id": rid}) for rid in rids[:1] * 5]
    await asyncio.gather(*releases)
    assert core.catalog["A-102"]["real_stock"] == 1
    clock[0] += 16 * 60
    again = await asyncio.gather(*(client.call("reserve", {"product_id": "A-102"}) for _ in range(50)))
    assert sum(r.get("ok", False) for r in again) == stock  # the lapsed ones were swept and re-sold
    clock[0] += 16 * 60
    await asyncio.gather(*(client.call("reservation_status", {"reservation_id": r["reservation_id"]}) for r in again
                           if r.get("ok")))  # fmt: skip
    assert core.catalog["A-102"]["real_stock"] == stock


async def test_random_reserve_release_expire_order_workload_conserves_stock(clock):
    """Random interleaving of every stock operation; stock is conserved while no confirm comes after a lapse."""
    core = MerchantCore("merchant_c")
    client = LocalMerchantClient(core)
    pid = "C-103"
    initial = core.catalog[pid]["real_stock"]
    rng = random.Random(2026)
    held: list[str] = []

    async def worker(i: int):
        for _ in range(40):
            await asyncio.sleep(0)
            op = rng.random()
            if op < 0.45:
                r = await client.call("reserve", {"product_id": pid, "qty": rng.choice([1, 1, 2])})
                if r.get("ok"):
                    held.append(r["reservation_id"])
            elif op < 0.70 and held:
                await client.call("release_reservation", {"reservation_id": rng.choice(held)})
            elif op < 0.85 and held:
                rid = rng.choice(held)
                co = await client.call("create_checkout", {"reservation_id": rid})
                if co.get("ok"):  # only active reservations reach an order here: no lapse in between
                    await client.call(
                        "confirm_order", {"checkout_id": co["checkout_id"], "payment_receipt": _receipt()}
                    )
            elif op < 0.90:
                clock[0] += rng.choice([60, 16 * 60])
            shelf, active, sold = _ledger(core, pid)
            assert shelf >= 0
            assert shelf + active + sold == initial, (shelf, active, sold)

    await asyncio.gather(*(worker(i) for i in range(30)))
    clock[0] += 61 * 60
    core.reserve("A-101")  # sweep
    shelf, active, sold = _ledger(core, pid)
    assert active == 0 and shelf + sold == initial and shelf >= 0


def test_late_confirm_after_lapse_does_not_oversell(clock):
    core = MerchantCore("merchant_a")
    pid = "A-104"  # real_stock 2
    initial = core.catalog[pid]["real_stock"]
    first = core.reserve(pid, qty=initial)["reservation_id"]
    co = core.create_checkout(first)["checkout_id"]
    clock[0] += 16 * 60  # the hold took longer than the reservation TTL
    assert core.reserve(pid, qty=initial)["ok"]  # another buyer gets the same units
    other = [rid for rid, r in core.reservations.items() if rid != first][0]
    late = core.confirm_order(co, _receipt())
    assert late == {"ok": False, "error": "OUT_OF_STOCK"}  # the lapsed buyer's units went to the other buyer
    assert core.confirm_order(core.create_checkout(other)["checkout_id"], _receipt())["ok"]
    sold = sum(r["qty"] for r in core.reservations.values() if r["status"] == "ordered")
    assert sold <= initial, f"sold {sold} units of a product with {initial} in stock"
