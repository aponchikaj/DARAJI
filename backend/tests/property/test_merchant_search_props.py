"""Property tests for merchants/core.MerchantCore.search_products on random queries and filters."""

from __future__ import annotations

import math
import time

import pytest

from daraji_backend.merchants import core
from daraji_backend.merchants.core import MerchantCore

from .gen import Gen, cases

WORDS = ["ყურსასმენი", "ყურსასმენები", "airpods", "wireless", "უსადენო", "შავი", "black", "X200", "x200",
         "case", "ქეისი", "bluetooth", "ბლუთუზი", "pro", "mini", "headphnes", "anc", "კაბელი", "usb"]  # fmt: skip


@pytest.fixture(scope="module")
def merchants() -> list[MerchantCore]:
    return [MerchantCore(m) for m in ("merchant_a", "merchant_b", "merchant_c")]


def gen_query(g: Gen) -> str:
    r = g.random()
    if r < 0.35:
        return " ".join(g.choice(WORDS) for _ in range(g.randint(1, 4)))
    if r < 0.45:
        return ""
    if r < 0.9:
        return g.text(60)
    return g.choice(["ა" * 50_000, "x " * 30_000, " ".join(WORDS * 400), "​" * 10_000, g.text(4000)])


def _relevance(m: MerchantCore, p: dict, query: str) -> tuple[int, float]:
    """Mirror of the documented rank: (query words matched, weighted score)."""
    words = list(dict.fromkeys(core._TOKEN.findall(core._norm(query))))[: core.MAX_QUERY_WORDS]
    f = m._fields(p)
    hits, score = 0, 0.0
    for q in (t for w in words if (t := core._terms(w))):
        s = sum(w for name, w in core._FIELD_WEIGHTS if core._matches(q, f[name]))
        if s:
            hits, score = hits + 1, score + s
    return hits, score


def test_search_never_raises_and_respects_filters(merchants):
    for g in cases(2500, "search"):
        m = g.choice(merchants)
        query = gen_query(g)
        max_price = g.choice([None, None, g.money(1, 400), 0.0, -1.0, math.nan, math.inf])
        category = g.choice([None, None, "headphones", "accessories", "ყურსასმენი", g.text(10), ""])
        color = g.choice([None, None, "black", "შავი", "white", g.text(6)])
        t0 = time.perf_counter()
        res = m.search_products(query=query, max_price=max_price, category=category or None, color=color)
        assert time.perf_counter() - t0 < 1.0, (g.seed_str, len(query))
        ids = [r["id"] for r in res]
        assert len(ids) == len(set(ids)) and set(ids) <= set(m.catalog), g.seed_str
        for r in res:
            p = m.catalog[r["id"]]
            assert r == MerchantCore._summary(p), g.seed_str  # typed fields only, no description
            if max_price is not None and not math.isnan(max_price):
                assert p["price"] <= max_price, g.seed_str
            if category:
                assert p.get("category") == core._resolve_category(category), g.seed_str
            if color and core._terms(color):  # a color without words (";") is no filter at all
                assert core._matches(core._terms(color), m._fields(p)["color"]), g.seed_str
        keys = [(-h, -s, m.catalog[i]["price"]) for i in ids for h, s in [_relevance(m, m.catalog[i], query)]]
        assert keys == sorted(keys), g.seed_str
        if not core._TOKEN.findall(core._norm(query)):  # no words: every product passing the filters, by price
            assert [k[2] for k in keys] == sorted(k[2] for k in keys), g.seed_str


def test_empty_query_returns_the_filtered_catalog(merchants):
    for g in cases(300, "search-empty"):
        m = g.choice(merchants)
        max_price = g.money(1, 400)
        res = m.search_products(query=g.choice(["", "   ", "!!!", "​"]), max_price=max_price)
        want = {
            pid for pid, p in m.catalog.items() if isinstance(p.get("price"), int | float) and p["price"] <= max_price
        }
        assert {r["id"] for r in res} == want, g.seed_str
