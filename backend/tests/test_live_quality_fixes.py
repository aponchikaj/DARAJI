"""Quality fixes found in live Gemini runs (2026-12-06)."""

from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace as NS

from daraji_backend.agent.shopper import Shopper
from daraji_backend.orchestrator.research import is_similar

# --- "ფასდაკლებით" (with a discount) is not cashback ------------------------------------------


class OneShot:
    provider, model = "fake", "fake-1"

    def __init__(self, cashback: bool):
        self.cashback, self.calls = cashback, 0

    async def chat(self, *, system, messages, tools):
        self.calls += 1
        if self.calls == 1:
            deadline = (date.today() + timedelta(days=5)).isoformat()
            tu = NS(
                type="tool_use",
                id="t1",
                name="propose_mandate",
                input={
                    "max_amount": 300,
                    "categories": ["headphones"],
                    "deadline": deadline,
                    "require_cashback": self.cashback,
                    "description_ka": "ყურსასმენი",
                },
            )
            return NS(content=[tu], stop_reason="tool_use")
        return NS(content=[NS(type="text", text="ok")], stop_reason="end_turn")


async def test_discount_request_does_not_require_cashback(h):
    shopper = Shopper(h.service, OneShot(cashback=True))
    out = await shopper.chat("web-cb000001", "უსადენო ყურსასმენი მინდა ფასდაკლებით, 300 ლარამდე")
    draft = next(e for e in out["events"] if e["type"] == "mandate_draft")
    assert draft["terms"]["require_cashback"] is False


async def test_explicit_cashback_request_is_kept(h):
    shopper = Shopper(h.service, OneShot(cashback=True))
    out = await shopper.chat("web-cb000002", "ყურსასმენი 300 ლარამდე, ქეშბექით მინდა")
    draft = next(e for e in out["events"] if e["type"] == "mandate_draft")
    assert draft["terms"]["require_cashback"] is True


# --- a sport headphone is not "similar" to an ANC one --------------------------------------------


def _p(price, tags, category="headphones"):
    return {"price": price, "category": category, "tags": tags}


def test_product_class_must_match():
    pro_x = _p(249, ["უსადენო", "anc", "wireless", "ყურსასმენი"])
    run5 = _p(139, ["უსადენო", "bluetooth", "sport", "ყურსასმენი"])
    x300 = _p(189, ["უსადენო", "anc", "wireless", "ყურსასმენი"])
    assert is_similar(pro_x, run5) is False
    assert is_similar(pro_x, x300) is True


def test_plain_wireless_matches_other_wireless_but_not_wired():
    s1 = _p(129, ["უსადენო", "bluetooth", "wireless", "ყურსასმენი"])
    studio = _p(179, ["სადენიანი", "studio", "ყურსასმენი"])
    run5 = _p(139, ["უსადენო", "bluetooth", "sport", "ყურსასმენი"])
    assert is_similar(s1, studio) is False
    assert is_similar(s1, run5) is True
