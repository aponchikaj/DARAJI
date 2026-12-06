"""Categories: one allowed list derived from the catalogs; catalog integrity; new-category P6 and research."""

from __future__ import annotations

import json
from datetime import date, timedelta
from types import SimpleNamespace

import httpx
import pytest

from daraji_backend.agent import shopper
from daraji_backend.agent.shopper import Session, Shopper
from daraji_backend.config import Settings
from daraji_backend.contracts import CheckoutClaims, CheckoutItem, MandateTerms
from daraji_backend.merchants import core as merchant_core
from daraji_backend.merchants.categories import CATEGORY_LABELS, DATA_DIR, catalog_categories, category_options
from daraji_backend.orchestrator.research import is_similar, model_key, research_product
from daraji_backend.policy import rules

MERCHANTS = ("merchant_a", "merchant_b", "merchant_c")
NEW = {"phones", "laptops", "tablets", "smartwatches", "tv", "gaming", "home_appliances", "cameras"}
REQUIRED = {
    "id": str,
    "name": str,
    "model": str,
    "color": str,
    "category": str,
    "tags": list,
    "price": float,
    "old_price": (float, type(None)),
    "in_stock": bool,
    "real_stock": int,
    "delivery_days": int,
    "promo_id": (str, type(None)),
    "description": str,
}
TODAY = date(2026, 12, 5)


def _catalog(mid: str) -> dict:
    return json.loads((DATA_DIR / f"{mid}.json").read_text(encoding="utf-8"))


def _products():
    for mid in MERCHANTS:
        data = _catalog(mid)
        for p in data["products"]:
            yield mid, data, p


# --- catalog integrity ---------------------------------------------------------------------------


def test_every_product_has_the_catalog_schema_and_a_unique_id():
    ids = []
    for mid, data, p in _products():
        assert set(p) - {"image"} == set(REQUIRED), (mid, p["id"])
        for key, typ in REQUIRED.items():
            assert isinstance(p[key], typ), (mid, p["id"], key)
            assert typ is bool or not isinstance(p[key], bool), (mid, p["id"], key)  # bool is an int subclass
        assert p["price"] > 0 and p["delivery_days"] >= 1 and p["real_stock"] >= 0, (mid, p["id"])
        assert p["old_price"] is None or p["old_price"] > p["price"], (mid, p["id"])
        assert p["tags"] and all(isinstance(t, str) and t for t in p["tags"]), (mid, p["id"])
        assert p["category"] in CATEGORY_LABELS, (mid, p["id"])
        if p["promo_id"]:
            assert p["promo_id"] in {x["promo_id"] for x in data.get("promos", [])}, (mid, p["id"])
        ids.append(p["id"])
    assert len(ids) == len(set(ids))


def test_every_product_has_30_days_of_price_history():
    for mid, _, p in _products():
        history = rules.price_history(mid, p["id"])
        assert history is not None and len(history) == 30, (mid, p["id"])


def test_every_shop_carries_every_new_category():
    for mid in MERCHANTS:
        assert NEW <= {p["category"] for p in _catalog(mid)["products"]}, mid


def test_honest_shops_have_real_stock_and_honest_discounts():
    for mid, _, p in _products():
        if mid == "merchant_b":
            continue
        assert p["in_stock"] and p["real_stock"] > 0, (mid, p["id"])
        claimed, real, _ = rules.real_discount(p["price"], p["old_price"], rules.price_history(mid, p["id"]))
        if p["old_price"]:
            assert real is not None and claimed - real <= rules.DISCOUNT_TOLERANCE_PTS, (mid, p["id"])


def test_merchant_b_lies_in_the_new_categories_too():
    new_b = [p for p in _catalog("merchant_b")["products"] if p["category"] in NEW]
    assert any(p["in_stock"] and p["real_stock"] == 0 for p in new_b)  # fake stock
    fake = [
        p
        for p in new_b
        if p["old_price"]
        and (d := rules.real_discount(p["price"], p["old_price"], rules.price_history("merchant_b", p["id"])))[1]
        is not None
        and d[0] - d[1] > rules.DISCOUNT_TOLERANCE_PTS
    ]
    assert len(fake) == len(new_b)  # every new B "discount" is inflated against the 30-day median


def test_new_promos_exclude_some_categories():
    a = {p["promo_id"]: p for p in _catalog("merchant_a")["promos"]}
    b = {p["promo_id"]: p for p in _catalog("merchant_b")["promos"]}
    assert a["A-TECH"]["excluded_categories"] == ["tv"]
    assert {"phones", "laptops", "tv"} <= set(b["BF-TECH"]["excluded_categories"])


# --- one source of truth -----------------------------------------------------------------------------


def _union() -> list[str]:
    return sorted({p["category"] for _, _, p in _products()})


def test_categories_are_the_sorted_union_of_the_catalogs():
    assert list(catalog_categories()) == _union()
    assert {"headphones", "accessories"} | NEW == set(_union())
    assert list(merchant_core.CATEGORIES) == _union()  # the merchant search filter accepts every one


def test_every_category_has_fixed_labels():
    for c in catalog_categories():
        ka, en = CATEGORY_LABELS[c]
        assert ka and en and ka != c and en != c


def test_tool_enums_equal_the_union():
    tools = {t["name"]: t for t in shopper.BASE_TOOLS}
    props = tools["propose_mandate"]["input_schema"]["properties"]
    assert props["categories"]["items"]["enum"] == _union()
    assert tools["search_products"]["input_schema"]["properties"]["category"]["enum"] == _union()
    for c in _union():
        assert c in shopper.SYSTEM  # the prompt names what the shops carry


async def test_categories_endpoint_returns_the_union_with_labels():
    from daraji_backend.orchestrator.app import create_app

    app = create_app(SimpleNamespace(s=Settings(_env_file=None)), None, run_background=False)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/api/categories")
    assert r.status_code == 200
    body = r.json()
    assert body == category_options()
    assert [x["id"] for x in body] == _union()
    by_id = {x["id"]: x for x in body}
    assert by_id["laptops"] == {"id": "laptops", "label_ka": "ლეპტოპები", "label_en": "Laptops"}
    assert all(set(x) == {"id", "label_ka", "label_en"} and x["label_ka"] and x["label_en"] for x in body)


# --- propose_mandate guard ----------------------------------------------------------------------------


@pytest.mark.parametrize("cats", [["furniture"], ["laptops", "furniture"], [], "laptops", [None]])
async def test_propose_mandate_rejects_categories_outside_the_list(cats):
    agent = object.__new__(Shopper)  # the guard runs before the service is touched
    deadline = (TODAY + timedelta(days=5)).isoformat()
    res = await agent._t_propose_mandate(Session("cat-1"), 5000, cats, deadline, False, "ლეპტოპი")
    assert res["ok"] is False and res["error"] == "UNKNOWN_CATEGORY"
    assert res["allowed"] == _union()


async def test_propose_mandate_accepts_a_laptop_mandate(h):
    agent = Shopper(h.service, None)
    deadline = (date.today() + timedelta(days=5)).isoformat()
    s = Session("cat-2")
    res = await agent._t_propose_mandate(s, 5000, ["laptops", "laptops"], deadline, False, "ლეპტოპი")
    assert res["ok"] is True and res["terms"]["categories"] == ["laptops"]
    assert h.service.db.get_mandate(res["mandate_id"]).terms.categories == ["laptops"]


# --- P6 and research on the new categories -----------------------------------------------------------


def _b_product(pid: str) -> dict:
    return next(p for p in _catalog("merchant_b")["products"] if p["id"] == pid)


def test_p6_flags_merchant_b_fake_laptop_discount():
    p = _b_product("B-303")  # MacBook Air M2: "was 4999", 30-day median ~3149
    assert p["category"] == "laptops" and p["old_price"] == 4999.0
    terms = MandateTerms(
        max_amount=5000, categories=["laptops"], deadline=TODAY + timedelta(days=7), auto_approve_limit=5000
    )
    checkout = CheckoutClaims(
        checkout_id="CO-B-1",
        merchant_id="merchant_b",
        items=[
            CheckoutItem(
                product_id=p["id"],
                name=p["name"],
                category=p["category"],
                unit_price=p["price"],
                old_price=p["old_price"],
            )
        ],
        total=p["price"],
        delivery_by=TODAY + timedelta(days=p["delivery_days"]),
        reservation_id="R-B-1",
    )
    ev = rules.Evidence(
        signature_ok=True,
        reservation_active=True,
        price_history=rules.price_history("merchant_b", p["id"]),
        today=TODAY,
    )
    d = rules.evaluate_purchase(terms, checkout, ev)
    assert d.outcome == "NEEDS_APPROVAL" and d.failed_rules == ["P6"]
    assert any("განცხადებულია -40%" in r for r in d.reasons_ka)
    # same checkout with a mandate for phones only: P2 denies (no widening by category)
    wrong = rules.evaluate_purchase(terms.model_copy(update={"categories": ["phones"]}), checkout, ev)
    assert wrong.outcome == "DENY" and "P2" in wrong.failed_rules


def test_p12_knows_the_new_category_words():
    assert "cat:laptops" in rules.intent_keywords("მინდა ლეპტოპი 5000 ლარამდე")
    assert "cat:phones" in rules.intent_keywords("I want a phone")
    assert "cat:tv" in rules.intent_keywords("ტელევიზორი")
    assert not {k for k in rules.intent_keywords("2 საათში ყურსასმენი") if k != "cat:headphones"}


def test_similar_matching_in_new_categories():
    a = {p["id"]: p for p in _catalog("merchant_a")["products"]}
    c = {p["id"]: p for p in _catalog("merchant_c")["products"]}
    iphone_a, iphone_c, s24_c, redmi_c = a["A-301"], c["C-301"], c["C-302"], c["C-303"]
    assert model_key(iphone_a["model"]) == model_key(iphone_c["model"])  # same model in two shops
    assert is_similar(iphone_a, s24_c)  # both flagship phones in the price band
    assert not is_similar(iphone_a, redmi_c)  # a budget phone is no equivalent (class + price band)
    dyson, robot, coffee = a["A-315"], a["A-316"], a["A-317"]
    assert not is_similar(coffee, robot) and not is_similar(robot, coffee)  # same category, other class
    assert not is_similar(dyson, coffee)
    ps5, xbox, switch = a["A-312"], a["A-313"], a["A-314"]
    assert is_similar(ps5, xbox) and not is_similar(ps5, switch)


async def test_research_finds_the_same_phone_at_a_local_shop(h):
    res = await research_product(h.service, "merchant_b", "B-301", today=TODAY)  # B's fake-stock iPhone 15
    assert res["ok"]
    same = {(o["merchant_id"], o["product_id"]) for o in res["alternatives"] if o["match"] == "same"}
    assert {("merchant_a", "A-301"), ("merchant_c", "C-301")} <= same
    assert res["verdict"] == "switch_recommended" and res["best"]["local"] is True
    assert res["best"]["product_id"] in {"A-301", "C-301"}
    assert all(o["category"] == "phones" for o in res["alternatives"])
