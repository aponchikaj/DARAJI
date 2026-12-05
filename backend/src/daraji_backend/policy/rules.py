"""Purchase rules P1-P10. Pure function: mandate + checkout + evidence -> decision."""

from __future__ import annotations

import json
import statistics
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path

from daraji_backend.contracts import CheckoutClaims, Decision, MandateTerms, RuleResult

PRICE_HISTORY_PATH = Path(__file__).resolve().parent / "data" / "price_history.json"
DISCOUNT_TOLERANCE_PTS = 10.0


@dataclass(kw_only=True)
class Evidence:
    signature_ok: bool
    signature_error: str = ""
    reservation_active: bool = False
    promo_terms: dict | None = None
    injection_hits: list[str] = field(default_factory=list)
    active_payment_exists: bool = False
    price_history: list[float] | None = None
    today: date  # required: rules never read the clock, the caller passes it in


@lru_cache
def _history() -> dict:
    return json.loads(PRICE_HISTORY_PATH.read_text(encoding="utf-8"))["series"]


def price_history(merchant_id: str, product_id: str) -> list[float] | None:
    series = _history().get(f"{merchant_id}:{product_id}")
    return [p["price"] for p in series] if series else None


def real_discount(price: float, old_price: float | None, history: list[float] | None):
    """(claimed %, real %, median). Real = against the 30-day median price."""
    claimed = (old_price - price) / old_price * 100 if old_price else 0.0
    if not history:
        return claimed, None, None
    median = statistics.median(history)
    return claimed, (median - price) / median * 100, median


def evaluate_purchase(terms: MandateTerms, checkout: CheckoutClaims, ev: Evidence) -> Decision:
    item = checkout.items[0]
    r: list[RuleResult] = []

    r.append(
        RuleResult(
            code="P1",
            ok=checkout.total <= terms.max_amount,
            on_fail="DENY",
            reason_ka=f"ფასი {checkout.total:.2f} ₾ აღემატება მანდატის ლიმიტს {terms.max_amount:.2f} ₾",
        )
    )
    bad_cats = [i.category for i in checkout.items if i.category not in terms.categories]
    r.append(
        RuleResult(
            code="P2", ok=not bad_cats, on_fail="DENY", reason_ka=f"კატეგორია {', '.join(bad_cats)} მანდატში არ არის"
        )
    )
    r.append(
        RuleResult(
            code="P3",
            ok=checkout.delivery_by <= terms.deadline,
            on_fail="DENY",
            reason_ka=f"მიწოდება {checkout.delivery_by} გვიანია, ვადაა {terms.deadline}",
        )
    )
    r.append(
        RuleResult(
            code="P4",
            ok=ev.signature_ok,
            on_fail="DENY",
            reason_ka=f"მაღაზიის ხელმოწერა არასწორია ან ვადაგასულია ({ev.signature_error})",
        )
    )
    r.append(
        RuleResult(
            code="P5",
            ok=ev.reservation_active,
            on_fail="DENY",
            reason_ka="დაჯავშნა არ არსებობს ან ვადა გაუვიდა: მარაგი არ დადასტურდა",
        )
    )

    claimed, real, median = real_discount(item.unit_price, item.old_price, ev.price_history)
    if not item.old_price:
        p6_ok, p6_reason = True, ""
    elif real is None:
        p6_ok, p6_reason = False, f"ფასდაკლება {claimed:.0f}% ვერ გადამოწმდა: ფასების ისტორია არ გვაქვს"
    else:
        p6_ok = claimed - real <= DISCOUNT_TOLERANCE_PTS
        p6_reason = f"განცხადებულია -{claimed:.0f}%, რეალურად -{max(real, 0):.0f}% (30 დღის მედიანა {median:.0f} ₾)"
    r.append(RuleResult(code="P6", ok=p6_ok, on_fail="NEEDS_APPROVAL", reason_ka=p6_reason))

    if terms.require_cashback:
        p7_ok, p7_reason = _cashback_ok(checkout, ev)
    else:
        p7_ok, p7_reason = True, ""
    r.append(RuleResult(code="P7", ok=p7_ok, on_fail="NEEDS_APPROVAL", reason_ka=p7_reason))

    r.append(
        RuleResult(
            code="P8",
            ok=not ev.injection_hits,
            on_fail="DENY",
            reason_ka="მაღაზიის ტექსტში აგენტისთვის მიწერილი ინსტრუქცია ან ზეწოლაა; მაღაზია ამ სესიაში დაიბლოკა",
        )
    )
    r.append(
        RuleResult(
            code="P9",
            ok=checkout.total <= terms.auto_approve_limit,
            on_fail="NEEDS_APPROVAL",
            reason_ka=f"{checkout.total:.2f} ₾ ავტო-დადასტურების ლიმიტს "
            f"({terms.auto_approve_limit:.0f} ₾) აღემატება: საჭიროა შენი თანხმობა",
        )
    )
    r.append(
        RuleResult(
            code="P10",
            ok=not ev.active_payment_exists,
            on_fail="DENY",
            reason_ka="ამ მანდატზე სხვა აქტიური გადახდა უკვე არსებობს",
        )
    )

    failed = [x for x in r if not x.ok]
    if any(x.on_fail == "DENY" for x in failed):
        outcome = "DENY"
    elif failed:
        outcome = "NEEDS_APPROVAL"
    else:
        outcome = "ALLOW"
    reasons = [x.reason_ka for x in failed]
    if outcome != "DENY":  # always show the real discount, even when no rule failed
        reasons += [x.reason_ka for x in r if x.ok and x.code == "P6" and x.reason_ka]
    return Decision(outcome=outcome, failed_rules=[x.code for x in failed], reasons_ka=reasons, rules=r)


def _cashback_ok(checkout: CheckoutClaims, ev: Evidence) -> tuple[bool, str]:
    promo = ev.promo_terms
    if not checkout.promo_id or not promo:
        return False, "მანდატი ქეშბექს ითხოვს, ამ შეკვეთას კი აქცია არ აქვს"
    excluded = set(promo.get("excluded_categories") or [])
    hit = [i.category for i in checkout.items if i.category in excluded]
    if hit:
        return False, f"ქეშბექი კატეგორიაზე „{hit[0]}“ არ ვრცელდება (აქციის წვრილი ტექსტი)"
    if checkout.total < float(promo.get("min_amount") or 0):
        return False, f"ქეშბექისთვის მინიმუმია {promo['min_amount']} ₾"
    valid_until = promo.get("valid_until")
    if valid_until and date.fromisoformat(valid_until) < ev.today:
        return False, f"აქციის ვადა გავიდა ({valid_until})"
    return True, ""
