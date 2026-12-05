"""Property tests for orchestrator/research.py: sort_key order, rank() choices, research_product never crashing."""

from __future__ import annotations

import asyncio
import math
from dataclasses import replace
from datetime import date, timedelta
from types import SimpleNamespace

from daraji_backend.orchestrator.research import (
    _valid_product,
    apply_mandate,
    build_offer,
    rank,
    research_product,
    sort_key,
)

from .gen import Gen, cases

TODAY = date(2026, 12, 6)
JUNK = [None, "abc", "", True, False, [], {}, math.nan, math.inf, -math.inf, -1, 0, 10**400, -(10**400), 1e308, 5e-324]


def gen_product(g: Gen, pid: str, *, valid: bool = True) -> dict:
    price = g.money(5, 400) if valid or g.random() < 0.7 else g.choice(JUNK)
    return {
        "id": pid,
        "name": g.choice(["X200", "Buds Mini", "ყურსასმენი", g.text(10)]),
        "category": g.choice(["headphones", "headphones", "accessories", None]),
        "price": price,
        "old_price": g.choice([None, None, round(float(price) * g.uniform(0.8, 2.0), 2) if valid else 1.0, *JUNK]),
        "in_stock": g.choice([True, False, None, "yes"]),
        "delivery_days": g.choice([0, 1, 2, 3, 5, 14, 1.5, None])
        if valid or g.random() < 0.5
        else g.choice([*JUNK, 10**7, 1e9, 4_000_000]),
        "promo_id": g.choice([None, "PR-1", "PR-2", 7, ""]),
        "model": g.choice(["X200", "x-200", "Pro X", "PRO_X", None, 5, g.word()]),
        "color": g.choice(["black", "შავი", None]),
        "tags": g.choice([["wireless"], ["wireless", "anc"], [], None, "wireless", [1, None, "anc"]]),
    }


def gen_promo(g: Gen) -> dict | None:
    if g.random() < 0.4:
        return None
    return {
        "ok": g.choice([True, True, False]),
        "cashback_percent": g.choice([5, 10, 20, 0, -10, 150, *JUNK]),
        "min_amount": g.choice([0, 50, 100, None, *JUNK]),
        "excluded_categories": g.choice([[], ["headphones"], "headphones", None, 5]),
        "valid_until": g.choice([None, "2026-12-31", "2026-12-01", "not-a-date", 20261231]),
    }


def gen_offer(g: Gen, mid: str, pid: str):
    """An Offer built the way research_product builds one (only products that pass _valid_product)."""
    while True:
        p = gen_product(g, pid, valid=g.random() < 0.8)
        if _valid_product(p):
            break
    profile = {"local": g.random() < 0.5, "name": mid, "city": g.choice([None, "თბილისი"])}
    o = build_offer(mid, p, profile=profile, promo=gen_promo(g), today=TODAY, liar=g.random() < 0.25)
    o.match = g.choice(["same", "similar"])
    max_amount = g.choice([None, None, g.money(10, 400)])
    deadline = g.choice([None, None, TODAY + timedelta(days=g.randint(0, 10))])
    apply_mandate(o, max_amount, deadline)
    return o


def test_valid_product_rejects_unusable_numbers_and_build_offer_never_raises():
    for g in cases(4000, "research-valid"):
        p = gen_product(g, "P", valid=g.random() < 0.5)
        if not _valid_product(p):
            continue
        o = build_offer("merchant_a", p, profile={"local": True}, promo=gen_promo(g), today=TODAY, liar=False)
        assert math.isfinite(o.effective_price) and o.effective_price <= o.price + 0.005, (g.seed_str, p)
        assert math.isfinite(o.claimed_discount_pct) and o.cashback_amount >= 0, (g.seed_str, p)
        assert o.delivery_days >= 0 and date.fromisoformat(o.delivery_by) >= TODAY, (g.seed_str, p)


def test_sort_key_is_a_total_order():
    for g in cases(800, "research-order"):
        offers = [gen_offer(g, f"m{i}", f"P{i}") for i in range(g.randint(2, 8))]
        keys = [sort_key(o) for o in offers]
        for a in keys:
            for b in keys:
                assert (a < b) + (a == b) + (a > b) == 1, (g.seed_str, a, b)  # trichotomy (no NaN)
        ordered = sorted(offers, key=sort_key)
        shuffled = offers[:]
        g.shuffle(shuffled)
        assert [sort_key(o) for o in sorted(shuffled, key=sort_key)] == [sort_key(o) for o in ordered], g.seed_str
        for x, y in zip(ordered, ordered[1:], strict=False):
            assert sort_key(x) <= sort_key(y), g.seed_str


def test_trust_first_then_local_first():
    for g in cases(3000, "research-trust"):
        a, b = gen_offer(g, "ma", "A"), gen_offer(g, "mb", "B")
        if a.trusted and not b.trusted:
            assert sort_key(a) < sort_key(b), (g.seed_str, a, b)
        if a.trusted == b.trusted and a.local and not b.local:
            assert sort_key(a) < sort_key(b), (g.seed_str, a, b)


def test_rank_never_recommends_an_ineligible_offer_and_keeps_the_first():
    switches = keeps = 0
    for g in cases(2500, "research-rank"):
        chosen = gen_offer(g, "m0", "C")
        chosen.match = "chosen"
        others = [gen_offer(g, f"m{i}", f"P{i}") for i in range(1, g.randint(1, 7))]
        res = rank(chosen, others)
        assert res["verdict"] in ("keep", "switch_recommended"), g.seed_str
        assert all(o["eligible"] for o in res["alternatives"]), g.seed_str
        assert not any(o["eligible"] for o in res["ineligible"]), g.seed_str
        best = res["best"]
        if best is not None:
            switches += 1
            assert res["verdict"] == "switch_recommended" and best["eligible"] is True, (g.seed_str, best)
            # a trusted eligible alternative always wins over an untrusted best
            if any(o.eligible and o.trusted for o in others):
                assert best["trusted"] is True, (g.seed_str, best)
        else:
            keeps += 1
            assert res["verdict"] == "keep", g.seed_str
        # chosen first in rank's own comparison (trust, locality, effective price) -> keep
        eligible = [o for o in others if o.eligible]
        head = (sort_key(chosen)[:2], chosen.effective_price)
        if chosen.eligible and all(head <= (sort_key(o)[:2], o.effective_price) for o in eligible):
            assert res["verdict"] == "keep", (g.seed_str, chosen, eligible)
        if not eligible:
            assert res["verdict"] == "keep", g.seed_str
    assert switches > 200 and keeps > 200, (switches, keeps)


def test_rank_is_independent_of_the_order_of_alternatives():
    for g in cases(1500, "research-perm"):
        chosen = replace(gen_offer(g, "m0", "C"), match="chosen")
        others = [gen_offer(g, f"m{i}", f"P{i}") for i in range(1, g.randint(2, 7))]
        a = rank(chosen, others)
        shuffled = others[:]
        g.shuffle(shuffled)
        b = rank(chosen, shuffled)
        assert a["verdict"] == b["verdict"], g.seed_str
        key = ("trusted", "local", "match", "effective_price", "delivery_days")
        if a["best"]:
            assert tuple(a["best"][k] for k in key) == tuple(b["best"][k] for k in key), g.seed_str


# --- research_product end to end against random fake merchants --------------------------------


class FakeService:
    def __init__(self, g: Gen):
        self.g = g
        n = g.randint(2, 4)
        self.merchants = {f"merchant_{c}": None for c in "abcd"[:n]}
        self.catalog = {
            mid: {f"{mid[-1].upper()}-{i}": gen_product(g, f"{mid[-1].upper()}-{i}", valid=g.random() < 0.75)
                  for i in range(g.randint(0, 5))}
            for mid in self.merchants
        }  # fmt: skip
        self.promos = {mid: {pid: gen_promo(g) for pid in ("PR-1", "PR-2")} for mid in self.merchants}
        self.profiles = {mid: {"ok": True, "local": g.random() < 0.5, "name": mid} for mid in self.merchants}
        blocked = {m for m in self.merchants if g.random() < 0.3}
        self.gateway = SimpleNamespace(blocked_merchants=blocked)
        self.audit = None

    async def merchant_call(self, mid: str, tool: str, args: dict):
        g = self.g
        r = g.random()
        if r < 0.03:
            raise ConnectionError("down")
        if r < 0.05:
            return g.choice([None, [], "oops", 5])
        if tool == "get_merchant_profile":
            return self.profiles[mid]
        if tool == "get_product":
            p = self.catalog[mid].get(args["product_id"])
            return {"ok": True, **p} if p else {"ok": False, "error": "NOT_FOUND"}
        if tool == "search_products":
            products = [{k: p.get(k) for k in ("id", "name", "category", "price")} for p in self.catalog[mid].values()]
            if g.random() < 0.05:
                products.append(g.choice([{"id": None}, "junk", {"id": 5}, {}]))
            return {"ok": True, "products": products}
        if tool == "get_promo_terms":
            promo = self.promos[mid].get(args["promo_id"])
            return promo if promo is not None else {"ok": False}
        raise AssertionError(tool)


def test_research_product_never_raises_and_never_recommends_blocked_or_ineligible():
    async def run_all():
        ran = 0
        for g in cases(600, "research-e2e"):
            svc = FakeService(g)
            mid = g.choice(list(svc.merchants))
            pids = list(svc.catalog[mid]) or ["NONE"]
            max_amount = g.choice([None, g.money(10, 400)])
            deadline = g.choice([None, TODAY + timedelta(days=g.randint(0, 10))])
            res = await research_product(
                svc, mid, g.choice(pids), max_amount=max_amount, deadline=deadline, today=TODAY
            )
            if not res.get("ok"):
                assert isinstance(res.get("error"), str), (g.seed_str, res)
                continue
            ran += 1
            blocked = svc.gateway.blocked_merchants
            assert all(o["merchant_id"] not in blocked for o in res["alternatives"] + res["ineligible"]), g.seed_str
            if mid in blocked:
                assert res["chosen"]["trusted"] is False, g.seed_str
            best = res["best"]
            if best is not None:
                assert best["eligible"] and best["merchant_id"] not in blocked, (g.seed_str, best)
                assert best["merchant_id"] != mid or best["product_id"] != res["chosen"]["product_id"], g.seed_str
        return ran

    assert asyncio.run(run_all()) > 150
