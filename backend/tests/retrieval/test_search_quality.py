"""AI-27: retrieval golden set for MerchantCore.search_products. Offline, no LLM, no DB."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from daraji_backend.merchants.core import MerchantCore

GOLDEN = json.loads((Path(__file__).parent / "golden.json").read_text(encoding="utf-8"))["queries"]
SUMMARY_KEYS = {"id", "name", "category", "price", "old_price", "in_stock", "delivery_days", "promo_id"}


@pytest.fixture(scope="module")
def cores():
    return {mid: MerchantCore(mid) for mid in ("merchant_a", "merchant_b", "merchant_c")}


def _recall_at_3(got: list[str], expected: list[str]) -> float:
    return len(set(got[:3]) & set(expected)) / min(len(expected), 3)


def test_golden_set_size():
    assert len(GOLDEN) >= 30


def test_recall_at_3(cores):
    scores, misses = [], []
    for case in GOLDEN:
        for mid, expected in case["expected"].items():
            if not expected:
                continue
            got = [p["id"] for p in cores[mid].search_products(case["q"])]
            r = _recall_at_3(got, expected)
            scores.append(r)
            if r < 1:
                misses.append((case["q"], mid, got[:3], expected))
    recall = sum(scores) / len(scores)
    assert recall >= 0.9, f"recall@3={recall:.3f}; misses: {misses}"


@pytest.mark.parametrize("case", [c for c in GOLDEN if c["kind"] == "negative"], ids=lambda c: c["q"])
def test_negatives_return_nothing(cores, case):
    for mid in case["expected"]:
        assert cores[mid].search_products(case["q"]) == []


@pytest.mark.parametrize("case", [c for c in GOLDEN if c["kind"] != "negative"], ids=lambda c: c["q"])
def test_no_result_for_merchant_without_match(cores, case):
    """Where a merchant has nothing relevant, the top hit must not be a wrong product category."""
    for mid, expected in case["expected"].items():
        got = [p["id"] for p in cores[mid].search_products(case["q"])]
        if expected:
            assert got and got[0] in expected, (case["q"], mid, got)


def test_shape_unchanged_and_empty_query_returns_all(cores):
    for core in cores.values():
        out = core.search_products("")
        assert len(out) == len(core.catalog)
        assert all(set(p) == SUMMARY_KEYS for p in out)


def test_ranked_by_relevance_then_price(cores):
    out = cores["merchant_b"].search_products("ყურსასმენის ბალიშები")
    assert out[0]["id"] == "B-201"
    out = cores["merchant_a"].search_products("ყურსასმენი")
    assert out[-1]["id"] == "A-201"  # the case only mentions headphones in its name


def test_max_price_still_filters(cores):
    out = cores["merchant_a"].search_products("ყურსასმენი", max_price=150)
    assert out and all(p["price"] <= 150 for p in out)


def test_category_and_color_filters(cores):
    a = cores["merchant_a"]
    assert {p["id"] for p in a.search_products("", category="accessories")} == {"A-201", "A-202"}
    assert {p["id"] for p in a.search_products("", category="ყურსასმენი", color="black")} == {"A-101", "A-104", "A-105"}
    assert [p["id"] for p in a.search_products("ყურსასმენი", color="ვერცხლისფერი")] == ["A-102"]
    assert a.search_products("", category="furniture") == []  # a category no catalog carries
    assert {p["id"] for p in a.search_products("", category="laptops")} == {"A-304", "A-305", "A-306"}
    # old calls (positional query, max_price) still work
    assert a.search_products("კაბელი", 20)[0]["id"] == "A-202"
