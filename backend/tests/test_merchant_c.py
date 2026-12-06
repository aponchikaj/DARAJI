"""AI-86: merchant C, an honest local shop (Batumi) on :8103, cheaper on a few items."""

from __future__ import annotations

from datetime import date

from daraji_backend.config import Settings
from daraji_backend.merchants import server
from daraji_backend.merchants.core import MerchantCore
from daraji_backend.orchestrator.research import HONEST_DISCOUNT_GAP_PTS, research_product
from daraji_backend.policy import rules

TODAY = date(2026, 12, 5)


def test_merchant_c_is_registered_everywhere():
    assert server.PORTS["merchant_c"] == 8103
    assert len(set(server.PORTS.values())) == len(server.PORTS)
    assert Settings(_env_file=None).MERCHANT_URLS["merchant_c"] == "http://localhost:8103/mcp"


def test_merchant_c_is_local_honest_and_has_30_days_of_history():
    core = MerchantCore("merchant_c")
    profile = core.get_merchant_profile()
    assert profile["local"] is True and profile["country"] == "GE" and profile["name"] == "მაღაზია C"
    assert 4 <= sum(p["category"] in ("headphones", "accessories") for p in core.catalog.values()) <= 6
    for pid, p in core.catalog.items():
        assert p["in_stock"] and p["real_stock"] > 0, pid  # honest: claimed stock is real
        history = rules.price_history("merchant_c", pid)
        assert len(history) == 30, pid
        claimed, real, _ = rules.real_discount(p["price"], p.get("old_price"), history)
        if p.get("old_price"):
            assert real is not None and claimed - real <= HONEST_DISCOUNT_GAP_PTS, pid


async def test_buds_mini_gets_the_cheaper_honest_local_buds_at_c(h):
    res = await research_product(h.service, "merchant_a", "A-103", today=TODAY)
    assert res["ok"] and res["verdict"] == "switch_recommended"
    best = res["best"]
    assert (best["merchant_id"], best["product_id"], best["match"]) == ("merchant_c", "C-102", "similar")
    assert best["local"] is True and best["trusted"] is True and best["discount_honest"] is True
    assert best["effective_price"] < res["chosen"]["effective_price"] == 89.0
    assert any("იაფია" in r for r in res["reasons_ka"])


async def test_x200_demo_still_recommends_a105_and_c_is_the_runner_up(h):
    res = await research_product(h.service, "merchant_b", "B-104", today=TODAY)
    assert res["best"]["product_id"] == "A-105"
    same = [(o["merchant_id"], o["product_id"]) for o in res["alternatives"] if o["match"] == "same"]
    assert same == [("merchant_a", "A-105"), ("merchant_c", "C-101")]  # C's X200 costs more than A's


async def test_a105_is_kept_although_c_also_sells_the_x200(h):
    res = await research_product(h.service, "merchant_a", "A-105", today=TODAY)
    assert res["verdict"] == "keep"
    assert res["alternatives"][0]["product_id"] == "C-101"


async def test_cheaper_local_cable_at_c(h):
    res = await research_product(h.service, "merchant_a", "A-202", today=TODAY)
    assert res["verdict"] == "switch_recommended" and res["best"]["product_id"] == "C-201"


async def test_compare_lists_merchant_c(h):
    data = await h.service.compare_products("ყურსასმენი")
    assert {"C-101", "C-102", "C-103"} <= {i["product_id"] for i in data["items"] if i["merchant_id"] == "merchant_c"}
