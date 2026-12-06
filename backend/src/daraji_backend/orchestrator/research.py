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
import json
import math
import re
import unicodedata
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from daraji_backend.policy import rules
from daraji_backend.policy.injection import QUARANTINED_NAME, typed_hits
from daraji_backend.util.clock import today_tbilisi

HONEST_DISCOUNT_GAP_PTS = 10.0  # P6: claimed vs real discount may differ by at most 10 points
SIMILAR_PRICE_BAND = (0.5, 1.6)  # an equivalent product costs 50%..160% of the chosen one
# category nouns: every product of the category carries one, so they say nothing about its class
GENERIC_TAGS = {
    "ყურსასმენი", "headphones", "აქსესუარი", "accessories",
    "სმარტფონი", "smartphone", "ტელეფონი", "ლეპტოპი", "laptop", "ნოუთბუქი", "პლანშეტი", "tablet",
    "სმარტსაათი", "smartwatch", "ტელევიზორი", "tv", "კონსოლი", "console", "ტექნიკა", "appliance",
    "ფოტოაპარატი", "camera", "კამერა",
}  # fmt: skip
# connectivity / commodity words: shared across a category, they say nothing about the product class
# (anc, sport, buds; flagship vs budget phone; ultrabook vs gaming laptop; oled vs led tv; vacuum vs coffee machine)
WEAK_TAGS = {"უსადენო", "wireless", "bluetooth", "5g", "4k", "wifi", "smarttv"}
TRUST_WINDOW_DAYS = 7  # AI-85: how far back the audit counts lies
AUDIT_PAGE = 500
AUDIT_MAX_PAGES = 40  # 20k entries per scan at most: the newest ones (the scan starts AUDIT_CAP below the head)
AUDIT_CAP = AUDIT_PAGE * AUDIT_MAX_PAGES
MAX_DELIVERY_DAYS = 3650  # a longer claimed delivery is unusable data (and today + days would pass year 9999)
MAX_CONCURRENT_CALLS = 8  # merchant MCP calls in flight per research (each is a network round trip in production)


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


def _service_now(service: Any) -> datetime:
    """The orchestrator's clock (aware) when it has one, else the wall clock."""
    clock = getattr(service, "clock", None)
    try:
        now = clock() if callable(clock) else None
    except Exception:
        now = None
    if isinstance(now, datetime):
        return now if now.tzinfo else now.replace(tzinfo=UTC)
    return datetime.now(UTC)


def _audit_start(audit: Any) -> int:
    """seq to scan after so the AUDIT_CAP newest entries are read (the window is about the recent past)."""
    try:
        with audit.lock:
            top = audit.conn.execute("SELECT coalesce(max(seq), 0) FROM audit_log").fetchone()[0]
        return max(0, int(top) - AUDIT_CAP)
    except Exception:  # an audit without a table (fakes): scan from the start
        return 0


def trust_from_audit(service: Any, days: int = TRUST_WINDOW_DAYS, *, now: datetime | None = None) -> TrustSignals:
    """Scan the audit log: reserve_failed with error OUT_OF_STOCK (actor = merchant id) and policy decisions
    that failed P8 (detail.merchant). Entries older than `days` are ignored. No audit -> no signals."""
    signals = TrustSignals(days=days)
    audit = getattr(service, "audit", None)
    if audit is None:
        return signals
    since = (now or _service_now(service)) - timedelta(days=days)
    after = _audit_start(audit)
    for e in _signal_entries(audit, after):
        action = e.get("action")
        if action not in SIGNAL_ACTIONS:
            continue
        ts = _parse_ts(e.get("ts"))
        if ts is None or ts < since:
            continue
        d = e.get("detail") or {}
        if action == "reserve_failed" and d.get("error") == "OUT_OF_STOCK" and e.get("actor"):
            signals.out_of_stock[e["actor"]] += 1
        elif action == "decision" and "P8" in (d.get("failed_rules") or []) and d.get("merchant"):
            signals.p8_blocked.add(d["merchant"])
    return signals


SIGNAL_ACTIONS = ("reserve_failed", "decision")


def _signal_entries(audit: Any, after: int):
    """Audit entries after `after` that can carry a trust signal, oldest first.

    Postgres audit: one query filtered by action (every research reads the window; reading and JSON-parsing all
    of its rows cost ~40 ms per call at 10k rows, on the event loop). Fakes without a table: the paged scan.
    """
    try:
        with audit.lock:
            rows = audit.conn.execute(
                "SELECT ts, actor, action, detail FROM audit_log WHERE seq > %s AND action = ANY(%s) ORDER BY seq",
                (after, list(SIGNAL_ACTIONS)),
            ).fetchall()
    except Exception:  # noqa: BLE001 - an audit without a table (fakes): page through entries()
        rows = None
    if isinstance(rows, list):
        for ts, actor, action, detail in rows:
            try:
                parsed = json.loads(detail) if isinstance(detail, str) else (detail or {})
            except ValueError:
                parsed = {}
            yield {"ts": ts, "actor": actor, "action": action, "detail": parsed if isinstance(parsed, dict) else {}}
        return
    for _ in range(AUDIT_MAX_PAGES):
        page = audit.entries(None, limit=AUDIT_PAGE, after_seq=after)
        yield from page
        if len(page) < AUDIT_PAGE:
            return
        after = page[-1]["seq"]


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
    if not isinstance(model, str):
        return ""
    return re.sub(r"[\s\-_]+", "", unicodedata.normalize("NFKC", model)).casefold()


def _num(v: Any) -> float | None:
    """A finite number from a merchant's typed field, else None (bools and strings are not numbers)."""
    if isinstance(v, bool) or not isinstance(v, int | float):
        return None
    try:
        f = float(v)  # a JSON int past float range (10**400) overflows: not a usable number
    except OverflowError:
        return None
    return f if math.isfinite(f) else None


def _valid_product(p: dict) -> bool:
    """Typed fields research does arithmetic on: price > 0, delivery_days missing or a non-negative number."""
    price = _num(p.get("price"))
    days = p.get("delivery_days")
    n_days = _num(days)
    return (
        price is not None
        and price > 0
        and (days is None or (n_days is not None and 0 <= n_days <= MAX_DELIVERY_DAYS))  # date math must not overflow
    )


def sort_key(o: Offer) -> tuple:
    match_rank = {"chosen": 0, "same": 0, "similar": 1}[o.match]
    return (not o.trusted, not o.local, match_rank, o.effective_price, o.delivery_days)


def _promo_cashback(promo: dict | None, price: float, category: str | None, today: date) -> tuple[float, float]:
    """(percent, amount) when the promo applies to this price and category, else (0, 0)."""
    if not promo or not promo.get("ok", True):
        return 0.0, 0.0
    excluded = promo.get("excluded_categories") or []
    if category and (not isinstance(excluded, list) or category in excluded):
        return 0.0, 0.0
    min_amount = _num(promo.get("min_amount") or 0)
    if min_amount is None or price < min_amount:
        return 0.0, 0.0
    valid = promo.get("valid_until")
    if valid:
        try:
            if date.fromisoformat(str(valid)) < today:
                return 0.0, 0.0
        except ValueError:  # malformed date: no cashback is the safe reading
            return 0.0, 0.0
    pct = _num(promo.get("cashback_percent") or 0)
    if pct is None or not 0 < pct <= 100:  # a negative or >100% promo must not reorder the ranking
        return 0.0, 0.0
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
    old = _num(product.get("old_price"))
    old = old if old and old > 0 else None  # a non-numeric or non-positive old price claims no discount
    claimed, real, _ = rules.real_discount(price, old, rules.price_history(merchant_id, product["id"]))
    claimed = max(claimed, -1e9)  # a price far above a tiny old price gives -inf, which round() cannot take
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


def _tags(p: dict) -> set[str]:
    tags = p.get("tags")
    return {t.casefold() for t in tags if isinstance(t, str)} if isinstance(tags, list) else set()


def is_similar(chosen: dict, other: dict) -> bool:
    if other.get("category") != chosen.get("category"):
        return False
    lo, hi = SIMILAR_PRICE_BAND
    if not lo * float(chosen["price"]) <= float(other["price"]) <= hi * float(chosen["price"]):
        return False
    a = _tags(chosen) - GENERIC_TAGS
    b = _tags(other) - GENERIC_TAGS
    strong_a, strong_b = a - WEAK_TAGS, b - WEAK_TAGS
    if strong_a:  # the chosen product has a class (anc, sport, buds, studio, wired): the alternative must share it
        return bool(strong_a & strong_b)
    weak_a = a & WEAK_TAGS
    if weak_a:  # e.g. plain wireless headphones: any wireless product of the category and price band
        return bool(weak_a & b)
    return True  # no specific tags on the chosen product: same category + price band is enough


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
    if not best.trusted:  # only reachable when the chosen offer is ineligible or untrusted too: say it
        out += [f"ყურადღება: {n}" for n in best.trust_notes_ka]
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
    ineligible = sorted([o for o in others if not o.eligible], key=sort_key)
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
    Merchant calls run concurrently (at most MAX_CONCURRENT_CALLS in flight); promo terms are read once per promo.
    A merchant that errors or is unreachable only drops its own offers.
    """
    now = _service_now(service)
    today = today or today_tbilisi(now)
    session_liars = set(liar_merchants or ())
    trust = trust_from_audit(service, now=now)
    liars = session_liars | trust.liars
    blocked = set(getattr(service.gateway, "blocked_merchants", ()) or ())

    def liar_notes(mid: str) -> list[str]:
        notes = trust.notes_ka(mid)
        if mid in session_liars and not trust.out_of_stock.get(mid):
            notes.insert(0, "ამ საუბარში მარაგზე მოიტყუა")
        if mid in blocked and mid not in trust.p8_blocked:
            notes.append("ინექციის მცდელობის გამო დაბლოკილია (P8)")
        return notes

    if merchant_id not in service.merchants:
        return {"ok": False, "error": "ასეთი მაღაზია არ არსებობს"}

    sem = asyncio.Semaphore(MAX_CONCURRENT_CALLS)

    async def call(mid: str, tool: str, args: dict) -> dict:
        async with sem:
            try:
                res = await service.merchant_call(mid, tool, args)
            except Exception as exc:  # one broken merchant must not sink the whole research
                return {"ok": False, "error": f"MERCHANT_UNAVAILABLE: {type(exc).__name__}"}
        return res if isinstance(res, dict) else {"ok": False, "error": "BAD_RESPONSE"}

    promo_tasks: dict[tuple[str, str], asyncio.Future] = {}

    async def promo_of(mid: str, promo_id: Any) -> dict | None:
        if not promo_id or not isinstance(promo_id, str):
            return None
        key = (mid, promo_id)
        if key not in promo_tasks:  # concurrent offers with the same promo share one call
            promo_tasks[key] = asyncio.ensure_future(call(mid, "get_promo_terms", {"promo_id": promo_id}))
        res = await promo_tasks[key]
        return res if res.get("ok") else None

    async def profile(mid: str) -> dict:
        res = await call(mid, "get_merchant_profile", {})
        return res if res.get("ok") else {"local": False}

    others = [m for m in service.merchants if m != merchant_id and m not in blocked]
    chosen_raw, *profile_list = await asyncio.gather(
        call(merchant_id, "get_product", {"product_id": product_id}),
        *(profile(m) for m in [merchant_id, *others]),
    )
    profiles = dict(zip([merchant_id, *others], profile_list, strict=True))
    if not chosen_raw.get("ok", True) or "price" not in chosen_raw:
        return {"ok": False, "error": chosen_raw.get("error", "NOT_FOUND")}
    if not _valid_product(chosen_raw):
        return {"ok": False, "error": "INVALID_PRODUCT"}
    chosen_raw = chosen_raw | {"id": product_id}
    chosen_model = model_key(chosen_raw.get("model"))
    chosen_promo = asyncio.ensure_future(promo_of(merchant_id, chosen_raw.get("promo_id")))  # overlaps the search

    async def candidate(mid: str, summary: Any) -> Offer | None:
        pid = summary.get("id") if isinstance(summary, dict) else None
        if not isinstance(pid, str) or not pid:
            return None
        full = await call(mid, "get_product", {"product_id": pid})
        if not full.get("ok", True) or typed_hits(full) or not _valid_product(full):
            return None  # quarantined typed fields and unusable numbers never reach the comparison
        full = full | {"id": pid}
        same = bool(chosen_model) and model_key(full.get("model")) == chosen_model
        if not same and not is_similar(chosen_raw, full):
            return None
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
        return o

    async def merchant_offers(mid: str) -> list[Offer | None]:
        res = await call(mid, "search_products", {"query": "", "category": chosen_raw.get("category")})
        products = res.get("products") if res.get("ok", True) else None
        if not isinstance(products, list):
            return []
        return list(await asyncio.gather(*(candidate(mid, p) for p in products)))

    per_merchant = await asyncio.gather(*(merchant_offers(m) for m in others))

    chosen = build_offer(
        merchant_id,
        chosen_raw,
        profile=profiles[merchant_id],
        promo=await chosen_promo,
        today=today,
        liar=merchant_id in liars or merchant_id in blocked,
        liar_notes_ka=liar_notes(merchant_id),
    )
    chosen.match = "chosen"
    # Typed text that tries to instruct the agent never reaches the result, the chosen product included.
    dirty = {h.split(":", 1)[0] for h in typed_hits(chosen_raw)}
    if "name" in dirty:
        chosen.name = QUARANTINED_NAME
    for f in ("model", "color", "category"):
        if f in dirty:
            setattr(chosen, f, None)
    apply_mandate(chosen, max_amount, deadline)
    offers = [o for batch in per_merchant for o in batch if o is not None]  # merchant order, then search order
    return {"ok": True, **rank(chosen, offers)}
