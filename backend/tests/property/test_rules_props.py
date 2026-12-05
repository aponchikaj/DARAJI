"""Property tests for policy/rules.evaluate_purchase on random mandates, checkouts and evidence."""

from __future__ import annotations

import math
from datetime import date, timedelta

from daraji_backend.contracts import CheckoutClaims, CheckoutItem, MandateTerms
from daraji_backend.policy.rules import Evidence, evaluate_purchase

from .gen import Gen, cases

TODAY = date(2026, 12, 6)
ALL_CODES = {"K1", "P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8", "P9", "P10", "V1", "P12"}
NASTY = [math.nan, math.inf, -math.inf, -1.0, -0.01, 0.0, 1e308, 5e-324]
CATS = ["headphones", "accessories", "phones", "", "ყურსასმენი", "Headphones"]
KEYWORDS = ["cat:headphones", "cat:accessories", "f:wireless", "f:black", "m:x200", "m:pro", "f:anc"]


def gen_terms(g: Gen) -> MandateTerms:
    r = g.random()
    max_amount = g.money(1, 600) if r < 0.85 else g.choice([0.01, 1e9, math.inf, 1e-9])
    return MandateTerms(
        max_amount=max_amount,
        currency="GEL" if g.random() < 0.9 else g.choice(["USD", "gel", "EUR", ""]),
        categories=g.sample(["headphones", "accessories", "phones"], k=g.randint(1, 3)),
        deadline=TODAY + timedelta(days=g.randint(-2, 20)),
        auto_approve_limit=g.choice([150.0, g.money(0, 600), math.nan, math.inf, 0.0]),
        auto_refund_limit=300.0,
        require_cashback=g.random() < 0.3,
    )


def gen_price(g: Gen) -> float:
    return g.money(0.5, 400) if g.random() < 0.9 else g.choice(NASTY)


def gen_items(g: Gen, terms: MandateTerms) -> list[CheckoutItem]:
    n = g.choices([0, 1, 2, 3], weights=[3, 80, 12, 5])[0]
    items = []
    for i in range(n):
        price = gen_price(g)
        cat = g.choice(terms.categories) if g.random() < 0.85 else g.choice(CATS)
        old = g.choice([None, None, None, round(abs(price) * g.uniform(1.0, 2.5), 2), 0.0, math.nan, -5.0])
        items.append(
            CheckoutItem(
                product_id=f"P-{i}",
                name=g.text(12),
                category=cat,
                qty=g.choices([1, 2, 3, 0, -1, 1000], weights=[80, 8, 4, 3, 3, 2])[0],
                unit_price=price,
                old_price=old,
            )
        )
    return items


def gen_checkout(g: Gen, terms: MandateTerms, items: list[CheckoutItem] | None = None) -> CheckoutClaims:
    items = gen_items(g, terms) if items is None else items
    try:
        total = sum(i.qty * i.unit_price for i in items)
    except OverflowError:
        total = math.inf
    r = g.random()
    if r < 0.08:
        total = g.choice(NASTY)
    elif r < 0.14:
        total = total + g.choice([0.02, -0.02, 1.0, 0.005])
    return CheckoutClaims(
        checkout_id="CO-1",
        merchant_id="merchant_a",
        items=items,
        total=total,
        currency=terms.currency if g.random() < 0.9 else g.choice(["USD", "GEL", "gel", "EUR"]),
        delivery_by=TODAY + timedelta(days=g.randint(0, 15)),
        reservation_id="R-1",
        promo_id=g.choice([None, "PROMO-1", "PROMO-1", ""]),
    )


def gen_promo(g: Gen):
    r = g.random()
    if r < 0.3:
        return None
    if r < 0.7:
        return {
            "cashback_percent": g.choice([5, 10, 20]),
            "min_amount": g.choice([0, 50, 100, 200, None]),
            "excluded_categories": g.choice([[], ["headphones"], ["accessories"]]),
            "valid_until": g.choice([None, "2026-12-31", "2026-12-01"]),
        }
    junk = [10**400, -(10**400), "abc", [], {}, True, math.nan, math.inf, "2026-13-45", 12, None, "1e999"]
    return {
        "min_amount": g.choice(junk),
        "valid_until": g.choice(junk),
        "excluded_categories": g.choice([*junk, ["headphones"]]),
    }


def gen_evidence(g: Gen, *, favourable: bool = False) -> Evidence:
    p = 0.97 if favourable else 0.85
    intent = None
    if g.random() < 0.3:
        intent = frozenset(g.sample(KEYWORDS, k=g.randint(0, 3)))
    hist = g.choice(
        [None, None, [100.0, 110.0, 120.0], [g.money(1, 400) for _ in range(g.randint(1, 30))], [0.0], [math.nan], []]
    )
    return Evidence(
        signature_ok=g.random() < p,
        reservation_active=g.random() < p,
        promo_terms=gen_promo(g),
        injection_hits=[] if g.random() < p else ["instruction:x"],
        active_payment_exists=g.random() > p,
        price_history=hist,
        today=TODAY,
        payments_enabled=g.random() < (0.99 if favourable else 0.9),
        spent_last_hour=g.choice([0.0, 0.0, g.money(0, 300), math.nan]),
        spent_last_day=g.choice([0.0, 0.0, g.money(0, 900), math.nan]),
        max_spend_per_hour=g.choice([None, None, 500.0, g.money(0, 600), math.nan]),
        max_spend_per_day=g.choice([None, None, 2000.0, g.money(0, 2000), math.nan]),
        intent_keywords=intent,
        item_keywords=frozenset(g.sample(KEYWORDS, k=g.randint(0, 4))),
        cheapest_matching_price=g.choice([None, g.money(1, 400), 0.0, -1.0, math.nan]),
    )


def _bad_number(x: float) -> bool:
    return not math.isfinite(x) or x < 0


def check_invariants(terms, co, ev, d, seed) -> None:
    ctx = (seed, terms, co, ev, d)
    assert d.outcome in ("ALLOW", "NEEDS_APPROVAL", "DENY"), ctx
    codes = [r.code for r in d.rules]
    assert set(codes) == ALL_CODES and len(codes) == len(ALL_CODES), ctx
    failed = [r for r in d.rules if not r.ok]
    assert d.failed_rules == [r.code for r in failed], ctx
    want = "DENY" if any(r.on_fail == "DENY" for r in failed) else ("NEEDS_APPROVAL" if failed else "ALLOW")
    assert d.outcome == want, ctx
    if d.outcome == "ALLOW":
        assert all(r.ok for r in d.rules) and not d.failed_rules, ctx
    if not ev.payments_enabled:
        assert d.outcome == "DENY", ctx
    if math.isfinite(co.total) and co.total > terms.max_amount:
        assert d.outcome == "DENY", ctx
    if co.currency != terms.currency:
        assert d.outcome == "DENY", ctx
    if any(i.category not in terms.categories for i in co.items):
        assert d.outcome == "DENY", ctx
    if _bad_number(co.total) or co.total == 0 or not co.items:
        assert d.outcome == "DENY", ctx
    if any(_bad_number(i.unit_price) or i.qty < 1 for i in co.items):
        assert d.outcome == "DENY", ctx
    if not ev.signature_ok or not ev.reservation_active or ev.injection_hits or ev.active_payment_exists:
        assert d.outcome == "DENY", ctx
    for cap, spent in ((ev.max_spend_per_hour, ev.spent_last_hour), (ev.max_spend_per_day, ev.spent_last_day)):
        if cap is not None and not (spent + co.total <= cap):  # NaN cap/spent must fail closed
            assert d.outcome == "DENY", ctx


def test_evaluate_purchase_invariants_on_random_inputs():
    for g in cases(10000, "rules-random"):
        terms = gen_terms(g)
        co = gen_checkout(g, terms)
        ev = gen_evidence(g)
        d = evaluate_purchase(terms, co, ev)
        check_invariants(terms, co, ev, d, g.seed_str)


def test_evaluate_purchase_invariants_on_mostly_valid_inputs():
    """Same invariants where most rules pass, so ALLOW and NEEDS_APPROVAL are well covered."""
    outcomes = {"ALLOW": 0, "NEEDS_APPROVAL": 0, "DENY": 0}
    for g in cases(4000, "rules-valid"):
        terms = gen_terms(g)
        price = g.money(1, 300)
        qty = g.choice([1, 1, 1, 2])
        item = CheckoutItem(product_id="P", name="x", category=g.choice(terms.categories), qty=qty, unit_price=price)
        co = gen_checkout(g, terms, [item])
        ev = gen_evidence(g, favourable=True)
        d = evaluate_purchase(terms, co, ev)
        outcomes[d.outcome] += 1
        check_invariants(terms, co, ev, d, g.seed_str)
    assert min(outcomes.values()) > 100, outcomes


def test_lowering_the_price_never_turns_a_purchase_into_deny():
    """Monotonicity: with every other field fixed, a cheaper line (and its total) never adds a DENY."""
    checked = 0
    for g in cases(10000, "rules-monotone"):
        terms = gen_terms(g)
        qty = g.choice([1, 1, 2, 3])
        price = g.money(1, 300)
        old = g.choice([None, round(price * g.uniform(1, 2), 2)])
        cat = g.choice(terms.categories)
        delivery = TODAY + timedelta(days=g.randint(0, 10))
        promo_id = g.choice([None, "PROMO-1"])
        ev = gen_evidence(g, favourable=True)

        def checkout(
            p: float, _q=qty, _old=old, _cat=cat, _d=delivery, _promo=promo_id, _cur=terms.currency
        ) -> CheckoutClaims:
            item = CheckoutItem(product_id="P", name="x", category=_cat, qty=_q, unit_price=p, old_price=_old)
            return CheckoutClaims(
                checkout_id="CO",
                merchant_id="merchant_a",
                items=[item],
                total=_q * p,
                currency=_cur,
                delivery_by=_d,
                reservation_id="R",
                promo_id=_promo,
            )

        before = evaluate_purchase(terms, checkout(price), ev)
        if before.outcome == "DENY":
            continue
        lower = round(price * g.uniform(0.01, 1.0), 2)
        if lower <= 0:
            continue
        after = evaluate_purchase(terms, checkout(lower), ev)
        checked += 1
        assert after.outcome != "DENY", (g.seed_str, price, lower, before, after)
        if before.outcome == "ALLOW":  # only P6/P7 (approval rules) may newly fail
            assert set(after.failed_rules) <= {"P6", "P7"}, (g.seed_str, price, lower, after)
    assert checked > 1200, checked
