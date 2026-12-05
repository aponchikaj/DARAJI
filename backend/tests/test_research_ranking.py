"""Research ranking details (AI-79 polish): price band edges, cashback conditions, ties, quarantined offers."""

from __future__ import annotations

from datetime import date

import pytest

from daraji_backend.orchestrator.research import (
    _promo_cashback,
    build_offer,
    is_similar,
    model_key,
    sort_key,
)

TODAY = date(2026, 12, 5)
CHOSEN = {"price": 100.0, "category": "headphones", "tags": ["wireless", "ყურსასმენი"]}


@pytest.mark.parametrize(
    ("price", "similar"),
    [(49.0, False), (50.0, True), (160.0, True), (161.0, False)],
)
def test_price_band_edges(price, similar):
    other = {"price": price, "category": "headphones", "tags": ["wireless"]}
    assert is_similar(CHOSEN, other) is similar


def test_generic_tags_alone_do_not_make_products_similar():
    other = {"price": 100.0, "category": "headphones", "tags": ["ყურსასმენი", "headphones"]}
    assert is_similar(CHOSEN, other) is False
    assert is_similar({**CHOSEN, "tags": []}, other) is True  # chosen has no specific tags: category + band


def test_other_category_is_never_similar():
    assert is_similar(CHOSEN, {"price": 100.0, "category": "accessories", "tags": ["wireless"]}) is False


def test_model_key_ignores_spaces_dashes_and_case():
    assert model_key("Pro X") == model_key("pro-x") == model_key("PRO_X") == "prox"
    assert model_key(None) == ""


PROMO = {"ok": True, "cashback_percent": 10, "min_amount": 100, "excluded_categories": ["headphones"]}


@pytest.mark.parametrize(
    ("promo", "price", "category", "expected"),
    [
        ({**PROMO, "excluded_categories": []}, 150.0, "headphones", (10.0, 15.0)),
        (PROMO, 150.0, "headphones", (0.0, 0.0)),  # excluded category (merchant B's fine print)
        ({**PROMO, "excluded_categories": []}, 90.0, "headphones", (0.0, 0.0)),  # below the minimum
        ({**PROMO, "excluded_categories": [], "valid_until": "2026-12-01"}, 150.0, "headphones", (0.0, 0.0)),
        (None, 150.0, "headphones", (0.0, 0.0)),
        ({"ok": False}, 150.0, "headphones", (0.0, 0.0)),
    ],
)
def test_cashback_conditions(promo, price, category, expected):
    assert _promo_cashback(promo, price, category, TODAY) == expected


def _offer(price, delivery, **kw):
    product = {"id": f"P{price}{delivery}", "price": price, "delivery_days": delivery, "category": "headphones"}
    return build_offer("merchant_a", product, profile={"local": True}, promo=None, today=TODAY, liar=False, **kw)


def test_equal_effective_price_falls_back_to_faster_delivery():
    slow, fast = _offer(100.0, 3), _offer(100.0, 1)
    assert sorted([slow, fast], key=sort_key)[0] is fast


def test_liar_flag_makes_an_offer_untrusted_with_a_georgian_note():
    product = {"id": "X", "price": 100.0, "delivery_days": 1, "category": "headphones"}
    o = build_offer("merchant_b", product, profile={"local": False}, promo=None, today=TODAY, liar=True)
    assert o.trusted is False and any("მოიტყუა" in n for n in o.trust_notes_ka)
    assert o.delivery_by == "2026-12-06" and o.effective_price == 100.0
