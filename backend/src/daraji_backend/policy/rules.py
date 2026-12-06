"""Purchase rules K1, P1-P10, V1, P12. Pure function: mandate + checkout + evidence -> decision.

K1 kill switch: PAYMENTS_ENABLED off -> DENY every purchase (checked first, also in create_hold).
V1 velocity: spend with a payment created in the last hour / day across ALL mandates + this total
   must stay within MAX_SPEND_PER_HOUR / MAX_SPEND_PER_DAY (P10 only limits one mandate).
P12 intent match (STEER-01): the item must carry every specific word of the user's request (model, feature,
   color) and, when the request names a model, cost at most INTENT_PRICE_TOLERANCE_PCT more than the
   cheapest matching alternative. Generic requests ("ყურსასმენი") never fail P12.
Reasons never echo merchant strings (category, signer, error text): only fixed Georgian text and
numbers or values the user set in the mandate.
"""

from __future__ import annotations

import json
import math
import re
import statistics
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path

from daraji_backend.contracts import CheckoutClaims, CheckoutItem, Decision, MandateTerms, RuleResult
from daraji_backend.policy.injection import normalize

KILL_SWITCH_REASON_KA = "გადახდები დროებით შეჩერებულია (kill switch)"
PRICE_HISTORY_PATH = Path(__file__).resolve().parent / "data" / "price_history.json"
DISCOUNT_TOLERANCE_PTS = 10.0
AMOUNT_TOLERANCE = 0.01  # GEL: the signed total must equal the sum of its lines to the tetri
INTENT_PRICE_TOLERANCE_PCT = 15.0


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
    payments_enabled: bool = True  # K1
    spent_last_hour: float = 0.0  # V1: totals with a payment created, all mandates
    spent_last_day: float = 0.0
    max_spend_per_hour: float | None = None  # None = no cap
    max_spend_per_day: float | None = None
    # P12: keywords from intent_keywords() (None = no recognisable intent: P12 passes)
    intent_keywords: frozenset[str] | None = None
    item_keywords: frozenset[str] = frozenset()
    cheapest_matching_price: float | None = None  # cheapest in-mandate item with every specific intent keyword
    intent_price_tolerance_pct: float = INTENT_PRICE_TOLERANCE_PCT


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
    if not median > 0:  # a zero/negative/NaN median says nothing about a discount (and must not divide by zero)
        return claimed, None, None
    return claimed, (median - price) / median * 100, median


# --- P12 intent keywords: a small fixed vocabulary, deterministic, no LLM ------------------------------
# Keyword forms: "cat:<category>", "f:<feature>", "m:<model token>". Georgian words match by prefix
# (case endings vary), Latin words exactly. Labels shown to the user come from these tables only.
_CATEGORY_WORDS: dict[str, tuple[str, ...]] = {
    "headphones": ("headphones", "headphone", "headset", "earphones", "earbuds", "earbud", "airpods",
                   "ყურსასმენ", "ყურსაცვამ", "ნაუშნიკ", "ეარპოდს", "ჰედფონ"),
    "accessories": ("accessories", "accessory", "case", "cable", "charger", "pads",
                    "აქსესუარ", "ქეის", "კაბელ", "დამტენ", "ბალიშ"),
    "phones": ("phone", "phones", "smartphone", "smartphones", "iphone", "ტელეფონ", "სმარტფონ", "მობილურ"),
    "laptops": ("laptop", "laptops", "notebook", "macbook", "ლეპტოპ", "ნოუთბუქ", "ნოუთბუკ"),
    "tablets": ("tablet", "tablets", "ipad", "პლანშეტ"),
    "smartwatches": ("smartwatch", "smartwatches", "სმარტსაათ"),
    "tv": ("tv", "television", "ტელევიზორ"),
    "gaming": ("console", "consoles", "playstation", "xbox", "nintendo", "კონსოლ", "ფლეისთეიშენ"),
    "home_appliances": ("vacuum", "appliance", "appliances", "coffee", "espresso", "მტვერსასრუტ"),
    "cameras": ("camera", "cameras", "ფოტოაპარატ", "კამერ"),
}  # fmt: skip
_FEATURE_WORDS: dict[str, tuple[str, ...]] = {
    "wireless": ("wireless", "bluetooth", "უსადენ", "ბლუთუ"),
    "wired": ("wired", "სადენიან"),
    "anc": ("anc", "ჩახშობ"),
    "black": ("black", "შავ"),
    "white": ("white", "თეთრ"),
    "silver": ("silver", "ვერცხლ"),
    "gray": ("gray", "grey", "რუხ", "ნაცრისფერ"),
    "blue": ("blue", "ლურჯ"),
}
# model words that name a product line without a digit ("Sonic Pro X", "Buds Mini", "Studio 7")
_MODEL_WORDS = frozenset({"pro", "mini", "max", "ultra", "plus", "lite", "studio"})
KEYWORD_LABELS_KA = {
    "cat:headphones": "ყურსასმენი",
    "cat:accessories": "აქსესუარი",
    "cat:phones": "ტელეფონი",
    "cat:laptops": "ლეპტოპი",
    "cat:tablets": "პლანშეტი",
    "cat:smartwatches": "სმარტსაათი",
    "cat:tv": "ტელევიზორი",
    "cat:gaming": "სათამაშო კონსოლი",
    "cat:home_appliances": "საყოფაცხოვრებო ტექნიკა",
    "cat:cameras": "ფოტოაპარატი",
    "f:wireless": "უსადენო",
    "f:wired": "სადენიანი",
    "f:anc": "ხმაურის ჩახშობა (ANC)",
    "f:black": "შავი",
    "f:white": "თეთრი",
    "f:silver": "ვერცხლისფერი",
    "f:gray": "რუხი",
    "f:blue": "ლურჯი",
}
_WORD = re.compile(r"\w+")
_LATIN = re.compile(r"[a-z0-9]+")
_MODEL_TOKEN = re.compile(r"(?=[a-z0-9]*[a-z])(?=[a-z0-9]*\d)[a-z0-9]{2,8}")


def _word_hits(word: str, table: dict[str, tuple[str, ...]]) -> set[str]:
    latin = bool(_LATIN.fullmatch(word))
    return {k for k, variants in table.items() for v in variants if (word == v if latin else word.startswith(v))}


def intent_keywords(text: str | None) -> frozenset[str]:
    """Normalized keywords of a request or a product's typed fields: categories, features, model tokens.

    "უსადენო ყურსასმენი X200" -> {"cat:headphones", "f:wireless", "m:x200"}. Prices, units and words
    outside the vocabulary are ignored, so an empty set means "nothing to match against".
    """
    out: set[str] = set()
    for w in _WORD.findall(normalize(text).casefold()):
        if _LATIN.fullmatch(w) and (w in _MODEL_WORDS or _MODEL_TOKEN.fullmatch(w)):
            out.add(f"m:{w}")
        out |= {f"cat:{c}" for c in _word_hits(w, _CATEGORY_WORDS)}
        out |= {f"f:{f}" for f in _word_hits(w, _FEATURE_WORDS)}
    return frozenset(out)


def item_keywords(product: dict) -> frozenset[str]:
    """Keywords of one product from its typed fields; the category comes from the category field only."""
    text = " ".join(
        str(v)
        for v in (product.get("name"), product.get("model"), product.get("color"), *(product.get("tags") or []))
        if v
    )
    kws = {k for k in intent_keywords(text) if not k.startswith("cat:")}
    if product.get("category"):
        kws.add(f"cat:{product['category']}")
    return frozenset(kws)


def _label(kw: str) -> str:
    return KEYWORD_LABELS_KA.get(kw) or (kw[2:].upper() if kw.startswith("m:") else "სხვა")


def specific(keywords: frozenset[str]) -> frozenset[str]:
    """The words that narrow a request beyond its category (model, feature, color)."""
    return frozenset(k for k in keywords if not k.startswith("cat:"))


def _amount_problem(terms: MandateTerms, checkout: CheckoutClaims) -> str:
    """Why the signed amount cannot be compared with the mandate ("" when it can). Fixed text, no merchant strings.

    A limit in GEL says nothing about a total in another currency; NaN/inf/negative/zero totals pass every `<=`
    comparison or none; a total that differs from its lines lets P6/P12 judge one price while TBC charges another.
    """
    if checkout.currency != terms.currency:
        return f"კალათის ვალუტა მანდატის ვალუტას ({terms.currency}) არ ემთხვევა"
    if not checkout.items:
        return "კალათა ცარიელია"
    lines = [(i.qty, i.unit_price) for i in checkout.items]
    if not math.isfinite(checkout.total) or checkout.total <= 0:
        return "კალათის ჯამი არავალიდურია"
    if any(q < 1 or not math.isfinite(p) or p < 0 for q, p in lines):
        return "კალათის პოზიციის რაოდენობა ან ფასი არავალიდურია"
    if abs(sum(q * p for q, p in lines) - checkout.total) > AMOUNT_TOLERANCE:
        return f"კალათის ჯამი {checkout.total:.2f} ₾ პოზიციების ჯამს არ ემთხვევა"
    return ""


def evaluate_purchase(terms: MandateTerms, checkout: CheckoutClaims, ev: Evidence) -> Decision:
    r: list[RuleResult] = []

    r.append(RuleResult(code="K1", ok=ev.payments_enabled, on_fail="DENY", reason_ka=KILL_SWITCH_REASON_KA))
    amount_problem = _amount_problem(terms, checkout)
    if not checkout.items:  # P5-P12 read the first line; an empty checkout is already denied by P1
        checkout = checkout.model_copy(
            update={"items": [CheckoutItem(product_id="", name="", category="", unit_price=0.0)]}
        )
    item = checkout.items[0]
    r.append(
        RuleResult(
            code="P1",
            ok=not amount_problem and checkout.total <= terms.max_amount,
            on_fail="DENY",
            reason_ka=amount_problem
            or f"ფასი {checkout.total:.2f} ₾ აღემატება მანდატის ლიმიტს {terms.max_amount:.2f} ₾",
        )
    )
    bad_cats = [i.category for i in checkout.items if i.category not in terms.categories]
    r.append(
        RuleResult(
            code="P2",
            ok=not bad_cats,
            on_fail="DENY",
            # the merchant's category string is never echoed (INJ-08): only the mandate's own categories
            reason_ka=f"პროდუქტის კატეგორია მანდატით დაშვებული არ არის (დაშვებულია: {', '.join(terms.categories)})",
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
            reason_ka="მაღაზიის ხელმოწერა არასწორია ან ვადაგასულია",  # detail goes to the audit, not here
        )
    )
    # one reservation backs one product line: a second line would be paid for without any stock check
    one_line = len(checkout.items) == 1
    r.append(
        RuleResult(
            code="P5",
            ok=ev.reservation_active and one_line,
            on_fail="DENY",
            reason_ka="დაჯავშნა არ არსებობს ან ვადა გაუვიდა: მარაგი არ დადასტურდა"
            if one_line
            else "კალათაში ერთზე მეტი პოზიციაა: დაჯავშნა მხოლოდ ერთს ფარავს",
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
    v1_ok, v1_reason = _velocity_ok(checkout.total, ev)
    r.append(RuleResult(code="V1", ok=v1_ok, on_fail="DENY", reason_ka=v1_reason))
    p12_ok, p12_reason = _intent_ok(checkout, ev)
    r.append(RuleResult(code="P12", ok=p12_ok, on_fail="NEEDS_APPROVAL", reason_ka=p12_reason))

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


def _velocity_ok(total: float, ev: Evidence) -> tuple[bool, str]:
    caps = (
        (ev.max_spend_per_hour, ev.spent_last_hour, "ბოლო 1 საათში"),
        (ev.max_spend_per_day, ev.spent_last_day, "ბოლო 24 საათში"),
    )
    for cap, spent, window in caps:
        if cap is not None and not spent + total <= cap + 1e-9:  # a NaN spend or cap fails closed
            return False, (
                f"ხარჯვის ლიმიტი: {window} დახარჯულია {spent:.2f} ₾, ამ შეკვეთით გახდება "
                f"{spent + total:.2f} ₾, ლიმიტია {cap:.2f} ₾"
            )
    return True, ""


def _intent_ok(checkout: CheckoutClaims, ev: Evidence) -> tuple[bool, str]:
    """P12. Reasons use only vocabulary labels, model tokens ([a-z0-9]{2,8}) and numbers."""
    intent = ev.intent_keywords
    if not intent:
        return True, ""
    got = ev.item_keywords
    problems: list[str] = []
    cats = {k for k in intent if k.startswith("cat:")}
    item_cats = {k for k in got if k.startswith("cat:")}
    if cats and item_cats and not cats & item_cats:
        problems.append(
            f"ითხოვე: {', '.join(_label(k) for k in sorted(cats))}; "
            f"შეკვეთაში: {', '.join(_label(k) for k in sorted(item_cats))}"
        )
    want = specific(intent)
    missing = sorted(want - got)
    if missing:
        have = sorted(k for k in specific(got) if k[:2] in {m[:2] for m in missing})
        problems.append(
            f"ითხოვე: {', '.join(_label(k) for k in missing)}; "
            f"შეკვეთაში: {', '.join(_label(k) for k in have) or 'ეს არ არის'}"
        )
    cheapest = ev.cheapest_matching_price
    names_model = any(k.startswith("m:") for k in want)
    if names_model and cheapest and checkout.total > cheapest * (1 + ev.intent_price_tolerance_pct / 100) + 1e-9:
        extra = (checkout.total - cheapest) / cheapest * 100
        problems.append(
            f"იგივე მოთხოვნაზე უფრო იაფი ვარიანტი არსებობს: {cheapest:.2f} ₾, ეს შეკვეთა {checkout.total:.2f} ₾ "
            f"(+{extra:.0f}%, დასაშვებია {ev.intent_price_tolerance_pct:.0f}%)"
        )
    if not problems:
        return True, ""
    return False, "მოთხოვნას არ ემთხვევა: " + "; ".join(problems)


def _cashback_ok(checkout: CheckoutClaims, ev: Evidence) -> tuple[bool, str]:
    promo = ev.promo_terms
    if not checkout.promo_id or not promo:
        return False, "მანდატი ქეშბექს ითხოვს, ამ შეკვეთას კი აქცია არ აქვს"
    # promo terms are merchant data: anything malformed fails the rule (approval), never crashes it, and the
    # reason shows parsed numbers and dates only, never the merchant's own strings
    unreadable = "აქციის პირობები ვერ წავიკითხე: ქეშბექი ვერ დადასტურდა"
    excluded = promo.get("excluded_categories") or []
    if not isinstance(excluded, list):
        return False, unreadable
    hit = [i.category for i in checkout.items if i.category in excluded]
    if hit:
        return False, "ქეშბექი ამ პროდუქტის კატეგორიაზე არ ვრცელდება (აქციის წვრილი ტექსტი)"
    try:
        min_amount = float(promo.get("min_amount") or 0)
        valid_until = promo.get("valid_until")
        until = date.fromisoformat(valid_until) if valid_until else None
    except (TypeError, ValueError, OverflowError):  # JSON ints past float range (10**400) overflow
        return False, unreadable
    if not math.isfinite(min_amount):
        return False, unreadable
    if checkout.total < min_amount:
        return False, f"ქეშბექისთვის მინიმუმია {min_amount:.2f} ₾"
    if until and until < ev.today:
        return False, f"აქციის ვადა გავიდა ({until.isoformat()})"
    return True, ""
