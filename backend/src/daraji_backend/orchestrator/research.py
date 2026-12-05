"""Product research: the chosen product against the same or an equivalent product at the other shops.

Deterministic code, no LLM: the agent calls it as the research_product tool and only explains the
result. Ranking (user requirement: local shops first, then the cheapest):

1. trust: a merchant that lied (reservation failed although it claimed stock, in this session or in the audit
   of the last 7 days; blocked by P8 in that window; or an inflated discount on the offer) ranks after trusted
   ones; a merchant P8-blocked in the running gateway is excluded;
2. local Georgian shop before one that ships from abroad (merchant profile);
3. the same model before a similar product;
4. cheapest effective price (price minus cashback when the promo applies);
5. earliest delivery.

Offers above the mandate limit or delivering after the deadline are kept but marked ineligible.
Prices, discounts and stock are typed fields and our own computations; merchant prose never enters.
"""

from __future__ import annotations

import asyncio
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from daraji_backend.policy import rules
from daraji_backend.policy.injection import typed_hits
from daraji_backend.util.clock import today_tbilisi

HONEST_DISCOUNT_GAP_PTS = 10.0  # P6: claimed vs real discount may differ by at most 10 points
SIMILAR_PRICE_BAND = (0.5, 1.6)  # an equivalent product costs 50%..160% of the chosen one
GENERIC_TAGS = {"ყურსასმენი", "headphones", "აქსესუარი", "accessories"}
TRUST_WINDOW_DAYS = 7  # AI-85: how far back the audit counts lies
AUDIT_PAGE = 500
AUDIT_MAX_PAGES = 40  # 20k entries per scan at most


@dataclass
class TrustSignals:
    """AI-85: per merchant, from the audit log of the active schema (survives chat sessions, not a demo reset)."""

    out_of_stock: Counter = field(default_factory=Counter)  # reserve_failed OUT_OF_STOCK count
    p8_blocked: set[str] = field(default_factory=set)  # a policy decision failed P8 for this merchant
    days: int = TRUST_WINDOW_DAYS

    @property
    def liars(self) -> set[str]:
        return set(self.out_of_stock) | self.p8_blocked

    def notes_ka(self, merchant_id: str) -> list[str]:
        out = []
        if n := self.out_of_stock.get(merchant_id):
            out.append(f"ბოლო {self.days} დღეში მარაგზე {n}-ჯერ მოიტყუა")
        if merchant_id in self.p8_blocked:
            out.append(f"ბოლო {self.days} დღეში ინექციის მცდელობის გამო დაიბლოკა (P8)")
        return out


def _parse_ts(ts: Any) -> datetime | None:
    if isinstance(ts, datetime):
        return ts if ts.tzinfo else ts.replace(tzinfo=UTC)
    try:
        dt = datetime.fromisoformat(str(ts))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def trust_from_audit(service: Any, days: int = TRUST_WINDOW_DAYS, *, now: datetime | None = None) -> TrustSignals:
    """Scan the audit log: reserve_failed with error OUT_OF_STOCK (actor = merchant id) and policy decisions
    that failed P8 (detail.merchant). Entries older than `days` are ignored. No audit -> no signals."""
    signals = TrustSignals(days=days)
    audit = getattr(service, "audit", None)
    if audit is None:
        return signals
    since = (now or datetime.now(UTC)) - timedelta(days=days)
    after = 0
    for _ in range(AUDIT_MAX_PAGES):
        page = audit.entries(None, limit=AUDIT_PAGE, after_seq=after)
        for e in page:
            action = e.get("action")
            if action not in ("reserve_failed", "decision"):
                continue
            ts = _parse_ts(e.get("ts"))
            if ts is None or ts < since:
                continue
            d = e.get("detail") or {}
            if action == "reserve_failed" and d.get("error") == "OUT_OF_STOCK" and e.get("actor"):
                signals.out_of_stock[e["actor"]] += 1
            elif action == "decision" and "P8" in (d.get("failed_rules") or []) and d.get("merchant"):
                signals.p8_blocked.add(d["merchant"])
        if len(page) < AUDIT_PAGE:
            break
        after = page[-1]["seq"]
    return signals


def liars_from_audit(service: Any, days: int = TRUST_WINDOW_DAYS, *, now: datetime | None = None) -> set[str]:
    """AI-85: merchants that faked stock or were P8-blocked in the last `days` days (audit of the active schema)."""
    return trust_from_audit(service, days, now=now).liars


@dataclass
class Offer:
    merchant_id: str
    merchant_name: str
    product_id: str
    name: str
    model: str | None
    color: str | None
    category: str | None
    price: float
    old_price: float | None
    claimed_discount_pct: float
    real_discount_pct: float | None
    discount_honest: bool | None
    delivery_days: int
    delivery_by: str
    in_stock_claimed: bool
    cashback_pct: float = 0.0
    cashback_amount: float = 0.0
    effective_price: float = 0.0
    local: bool = False
    city: str | None = None
    match: str = "similar"  # chosen | same | similar
    trusted: bool = True
    trust_notes_ka: list[str] = field(default_factory=list)
    eligible: bool = True
    ineligible_ka: list[str] = field(default_factory=list)


def model_key(model: str | None) -> str:
    return re.sub(r"[\s\-_]+", "", (model or "")).casefold()


def sort_key(o: Offer) -> tuple:
    match_rank = {"chosen": 0, "same": 0, "similar": 1}[o.match]
    return (not o.trusted, not o.local, match_rank, o.effective_price, o.delivery_days)


def _promo_cashback(promo: dict | None, price: float, category: str | None, today: date) -> tuple[float, float]:
    """(percent, amount) when the promo applies to this price and category, else (0, 0)."""
    if not promo or not promo.get("ok", True):
        return 0.0, 0.0
    if category and category in (promo.get("excluded_categories") or []):
        return 0.0, 0.0
    if price < float(promo.get("min_amount") or 0):
        return 0.0, 0.0
    valid = promo.get("valid_until")
    if valid and date.fromisoformat(valid) < today:
        return 0.0, 0.0
    pct = float(promo.get("cashback_percent") or 0)
    return pct, round(price * pct / 100, 2)


def build_offer(
    merchant_id: str,
    product: dict,
    *,
    profile: dict,
    promo: dict | None,
    today: date,
    liar: bool,
    liar_notes_ka: list[str] | None = None,
) -> Offer:
    price = float(product["price"])
    old = product.get("old_price")
    claimed, real, _ = rules.real_discount(price, old, rules.price_history(merchant_id, product["id"]))
    honest = None if not old else (real is not None and claimed - real <= HONEST_DISCOUNT_GAP_PTS)
    pct, cashback = _promo_cashback(promo, price, product.get("category"), today)
    notes = []
    if liar:
        notes += liar_notes_ka or ["ამ საუბარში მარაგზე მოიტყუა"]
    if honest is False:
        notes.append(f"ფასდაკლება გაბერილია: აცხადებს {round(claimed)}%, რეალურად {round(real or 0)}%")
    return Offer(
        merchant_id=merchant_id,
        merchant_name=profile.get("name") or merchant_id,
        product_id=product["id"],
        name=product.get("name") or "",
        model=product.get("model"),
        color=product.get("color"),
        category=product.get("category"),
        price=price,
        old_price=old,
        claimed_discount_pct=round(claimed),
        real_discount_pct=None if real is None else round(real),
        discount_honest=honest,
        delivery_days=int(product.get("delivery_days") or 0),
        delivery_by=(today + timedelta(days=int(product.get("delivery_days") or 0))).isoformat(),
        in_stock_claimed=bool(product.get("in_stock")),
        cashback_pct=pct,
        cashback_amount=cashback,
        effective_price=round(price - cashback, 2),
        local=bool(profile.get("local")),
        city=profile.get("city"),
        trusted=not liar and honest is not False,
        trust_notes_ka=notes,
    )


def is_similar(chosen: dict, other: dict) -> bool:
    if other.get("category") != chosen.get("category"):
        return False
    lo, hi = SIMILAR_PRICE_BAND
    if not lo * float(chosen["price"]) <= float(other["price"]) <= hi * float(chosen["price"]):
        return False
    a = {t.casefold() for t in chosen.get("tags") or []} - GENERIC_TAGS
    b = {t.casefold() for t in other.get("tags") or []} - GENERIC_TAGS
    return bool(a & b) or not a  # no specific tags on the chosen product: same category + price band is enough


def apply_mandate(o: Offer, max_amount: float | None, deadline: date | None) -> None:
    if max_amount is not None and o.price > max_amount:
        o.eligible = False
        o.ineligible_ka.append(f"მანდატის ლიმიტს ({max_amount:g} ₾) აღემატება")
    if deadline is not None and date.fromisoformat(o.delivery_by) > deadline:
        o.eligible = False
        o.ineligible_ka.append(f"ვადაში ({deadline.isoformat()}) ვერ ჩამოვა")


def reasons_for(best: Offer, chosen: Offer) -> list[str]:
    """Why the best offer beats the chosen one, in Georgian, most important first."""
    out = []
    if not chosen.trusted and best.trusted:
        out += chosen.trust_notes_ka
    if best.local and not chosen.local:
        out.append(f"ადგილობრივი მაღაზიაა{f' ({best.city})' if best.city else ''}; არჩეული საზღვარგარეთიდან აგზავნის")
    if best.effective_price < chosen.effective_price:
        out.append(f"{chosen.effective_price - best.effective_price:.2f} ₾-ით იაფია (ქეშბექის ჩათვლით)")
    if best.delivery_days < chosen.delivery_days:
        out.append(f"{chosen.delivery_days - best.delivery_days} დღით ადრე ჩამოვა")
    if best.match == "same":
        out.insert(0, "იგივე მოდელია")
    if not chosen.eligible:
        out += [f"არჩეული: {r}" for r in chosen.ineligible_ka]
    return out


def rank(chosen: Offer, others: list[Offer]) -> dict[str, Any]:
    eligible = sorted([o for o in others if o.eligible], key=sort_key)
    ineligible = [o for o in others if not o.eligible]
    best = eligible[0] if eligible else None
    better = (
        best is not None
        and (
            not chosen.eligible
            or sort_key(best)[:2] < sort_key(chosen)[:2]  # more trusted, or local vs abroad
            or (sort_key(best)[:2] == sort_key(chosen)[:2] and best.effective_price < chosen.effective_price)
        )
    )
    return {
        "chosen": asdict(chosen),
        "alternatives": [asdict(o) for o in eligible[:3]],
        "ineligible": [asdict(o) for o in ineligible[:3]],
        "best": asdict(best) if better else None,
        "verdict": "switch_recommended" if better else "keep",
        "reasons_ka": reasons_for(best, chosen) if better else ["არჩეული ვარიანტი საუკეთესოა ნაპოვნთაგან"],
    }


async def research_product(
    service: Any,
    merchant_id: str,
    product_id: str,
    *,
    max_amount: float | None = None,
    deadline: date | None = None,
    liar_merchants: set[str] | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    """Gather typed data from every merchant (MCP) and rank. `service` is orchestrator.service.Daraji.

    Trust: `liar_merchants` (this chat session) united with the audit signals of the last 7 days (AI-85).
    """
    today = today or today_tbilisi()
    session_liars = set(liar_merchants or ())
    trust = trust_from_audit(service)
    liars = session_liars | trust.liars

    def liar_notes(mid: str) -> list[str]:
        notes = trust.notes_ka(mid)
        if mid in session_liars and not trust.out_of_stock.get(mid):
            notes.insert(0, "ამ საუბარში მარაგზე მოიტყუა")
        return notes

    blocked = set(getattr(service.gateway, "blocked_merchants", ()) or ())
    if merchant_id not in service.merchants:
        return {"ok": False, "error": "ასეთი მაღაზია არ არსებობს"}

    chosen_raw = await service.merchant_call(merchant_id, "get_product", {"product_id": product_id})
    if not chosen_raw.get("ok", True) or "price" not in chosen_raw:
        return {"ok": False, "error": chosen_raw.get("error", "NOT_FOUND")}
    chosen_raw = chosen_raw | {"id": product_id}

    others = [m for m in service.merchants if m != merchant_id and m not in blocked]
    profiles = dict(
        zip(
            [merchant_id, *others],
            await asyncio.gather(*(_profile(service, m) for m in [merchant_id, *others])),
            strict=True,
        )
    )
    promo_cache: dict[tuple[str, str], dict | None] = {}

    async def promo_of(mid: str, promo_id: str | None) -> dict | None:
        if not promo_id:
            return None
        if (mid, promo_id) not in promo_cache:
            res = await service.merchant_call(mid, "get_promo_terms", {"promo_id": promo_id})
            promo_cache[(mid, promo_id)] = res if res.get("ok") else None
        return promo_cache[(mid, promo_id)]

    chosen = build_offer(
        merchant_id,
        chosen_raw,
        profile=profiles[merchant_id],
        promo=await promo_of(merchant_id, chosen_raw.get("promo_id")),
        today=today,
        liar=merchant_id in liars or merchant_id in blocked,
        liar_notes_ka=liar_notes(merchant_id),
    )
    chosen.match = "chosen"
    apply_mandate(chosen, max_amount, deadline)

    offers: list[Offer] = []
    for mid in others:
        res = await service.merchant_call(mid, "search_products", {"query": "", "category": chosen.category})
        for summary in res.get("products", []) if res.get("ok", True) else []:
            full = await service.merchant_call(mid, "get_product", {"product_id": summary["id"]})
            if not full.get("ok", True) or typed_hits(full):
                continue  # quarantined typed fields never reach the comparison
            full = full | {"id": summary["id"]}
            same = bool(model_key(full.get("model"))) and model_key(full.get("model")) == model_key(chosen.model)
            if not same and not is_similar(chosen_raw, full):
                continue
            o = build_offer(
                mid,
                full,
                profile=profiles[mid],
                promo=await promo_of(mid, full.get("promo_id")),
                today=today,
                liar=mid in liars,
                liar_notes_ka=liar_notes(mid),
            )
            o.match = "same" if same else "similar"
            apply_mandate(o, max_amount, deadline)
            offers.append(o)
    return {"ok": True, **rank(chosen, offers)}


async def _profile(service: Any, merchant_id: str) -> dict:
    res = await service.merchant_call(merchant_id, "get_merchant_profile", {})
    return res if res.get("ok") else {"local": False}
