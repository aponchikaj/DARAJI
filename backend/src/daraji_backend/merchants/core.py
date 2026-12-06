"""Merchant logic without MCP. Both merchants share this code and differ only by JSON and flags.

in_stock is what the merchant shows. Only reserve() knows real_stock.
"""

from __future__ import annotations

import json
import re
import secrets
import time
import unicodedata
from datetime import timedelta
from pathlib import Path
from typing import Any

from daraji_backend.ap2 import mandates
from daraji_backend.merchants.categories import catalog_categories
from daraji_backend.util.clock import today_tbilisi

DATA_DIR = Path(__file__).resolve().parent / "data"
ORDER_STATUSES = ("preparing", "shipped", "delivered", "cancelled")


def product_image(product: dict | None, data_dir: Path | None = None) -> Path | None:
    """Optional per-product reference photo (`image`, relative to data/, inside data/images/) for the Inspector.

    Never exposed through get_product/_summary. Missing, absolute, URL or out-of-tree values -> None.
    """
    value = (product or {}).get("image")
    if not isinstance(value, str) or not value or "://" in value or Path(value).is_absolute():
        return None
    root = (data_dir or DATA_DIR).resolve()
    path = (root / value).resolve()
    if not path.is_relative_to(root / "images") or not path.is_file():
        return None
    return path


def catalog_images(data_dir: Path | None = None) -> dict[str, Path]:
    """product_id -> existing reference photo, over every merchant_*.json (for the photo-reuse check)."""
    root = data_dir or DATA_DIR
    out: dict[str, Path] = {}
    for f in sorted(root.glob("merchant_*.json")):
        for p in json.loads(f.read_text(encoding="utf-8")).get("products", []):
            if path := product_image(p, root):
                out[p["id"]] = path
    return out


# --- search: Georgian-aware lexical matcher (no vectors: 10 products, the problem is morphology) --------

# Georgian case/plural endings, longest first. Stripped only for matching, and only while >= 3 letters remain.
_KA_SUFFIXES = sorted(
    ["ებისთვის", "ისთვის", "ებში", "ებზე", "ებით", "ებთან", "ების", "ებს", "ები", "ში", "ზე", "თან", "ად", "ით",
     "ის", "მა", "ს", "ო", "ი", "ე"],
    key=len,
    reverse=True,
)  # fmt: skip
_MIN_STEM = 3
MAX_QUERY_WORDS = 32  # distinct query words scored; a huge query must not cost seconds per search
MAX_RESERVE_QTY = 10
MAX_TTL_MINUTES = 60
_KA = re.compile(r"[\u10a0-\u10ff\u1c90-\u1cbf]")
_TOKEN = re.compile(r"\w+")

# concept -> variants (English, Georgian, transliterated). A concept that is also a catalog category
# lets "ყურსასმენი" or "airpods" match the category field too.
ALIASES: dict[str, list[str]] = {
    "headphones": ["headphones", "headphone", "headset", "earphones", "earbuds", "earbud", "buds", "airpods",
                   "ყურსასმენი", "ყურსაცვამი", "ეარპოდსი", "ეარფოდსი", "ნაუშნიკი", "ჰედფონი"],
    "wireless": ["wireless", "bluetooth", "უსადენო", "ბლუთუზი", "ბლუთუსი", "ბლუთუს"],
    "wired": ["wired", "სადენიანი"],
    "case": ["case", "cover", "ქეისი", "ჩასადები", "ბუდე"],
    "cable": ["cable", "cord", "charger", "კაბელი", "დამტენი", "შნური", "usb"],
    "pads": ["pads", "cushions", "ბალიში"],
    "accessories": ["accessories", "accessory", "აქსესუარი"],
    "phones": ["phone", "phones", "smartphone", "mobile", "iphone", "ტელეფონი", "სმარტფონი", "მობილური"],
    "laptops": ["laptop", "laptops", "macbook", "ლეპტოპი", "ნოუთბუქი", "ნოუთბუკი"],
    "tablets": ["tablet", "tablets", "ipad", "პლანშეტი", "ტაბლეტი"],
    "smartwatches": ["smartwatch", "smartwatches", "სმარტსაათი"],
    "tv": ["tv", "television", "televisions", "ტელევიზორი", "ტელევიზია"],
    "gaming": ["console", "consoles", "playstation", "xbox", "nintendo", "კონსოლი", "ფლეისთეიშენი"],
    "home_appliances": ["appliance", "appliances", "vacuum", "მტვერსასრუტი", "ტექნიკა"],
    "cameras": ["camera", "cameras", "ფოტოაპარატი", "კამერა"],
    "anc": ["anc", "noise", "ჩახშობა", "ხმაურის"],
    "black": ["black", "შავი"],
    "white": ["white", "თეთრი"],
    "silver": ["silver", "ვერცხლისფერი", "ვერცხლი"],
    "gray": ["gray", "grey", "რუხი", "ნაცრისფერი"],
    "blue": ["blue", "ლურჯი"],
}  # fmt: skip
CATEGORIES = catalog_categories()  # union of every merchant_*.json category (merchants/categories.py)
# per query word: name > tags > category > color/model
_FIELD_WEIGHTS = (("name", 3.0), ("tags", 2.0), ("category", 1.5), ("color", 1.0), ("model", 1.0))


def _norm(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def _stem(word: str) -> str:
    if _KA.search(word):
        for suf in _KA_SUFFIXES:
            if word.endswith(suf) and len(word) - len(suf) >= _MIN_STEM:
                return word[: -len(suf)]
        return word
    if len(word) > 4 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _within_one_edit(a: str, b: str) -> bool:
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = j = edits = 0
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            i += 1
            j += 1
            continue
        edits += 1
        if edits > 1:
            return False
        if len(a) == len(b):
            if i + 1 < len(a) and a[i] == b[j + 1] and a[i + 1] == b[j]:  # transposition
                i += 2
                j += 2
                continue
            i += 1
        j += 1
    return edits + (len(b) - j) + (len(a) - i) <= 1


def _close(a: str, b: str) -> bool:
    """Same stem, a prefix of it (>= 4 letters), or one typo away (>= 5 letters)."""
    if a == b:
        return True
    short = min(len(a), len(b))
    if short >= 4 and (a.startswith(b) or b.startswith(a)):
        return True
    return short >= 5 and _within_one_edit(a, b)


_ALIAS_STEMS = [(_stem(_norm(v)), concept) for concept, vs in ALIASES.items() for v in vs]


def _terms(text: str) -> set[str]:
    """Stems of the words in text, plus @concept for every alias they match."""
    out: set[str] = set()
    for w in _TOKEN.findall(_norm(text)):
        if w.isdigit() or len(w) < 2:
            continue
        st = _stem(w)
        out.add(st)
        out |= {f"@{c}" for v, c in _ALIAS_STEMS if (v == st if len(v) < 4 else _close(st, v))}
    return out


def _matches(q: set[str], field: set[str]) -> bool:
    if q & field:
        return True
    return any(_close(a, b) for a in q if not a.startswith("@") for b in field if not b.startswith("@"))


def _resolve_category(category: str) -> str | None:
    c = _norm(category).strip()
    if c in CATEGORIES:
        return c
    hits = [t[1:] for t in _terms(c) if t.startswith("@") and t[1:] in CATEGORIES]
    return hits[0] if hits else None


class MerchantCore:
    def __init__(self, merchant_id: str, data_path: Path | None = None):
        self.merchant_id = merchant_id
        self.data_path = data_path or DATA_DIR / f"{merchant_id}.json"
        self._load()

    def _load(self) -> None:
        data = json.loads(self.data_path.read_text(encoding="utf-8"))
        self.name: str = data["name"]
        self.flags: dict[str, Any] = data.get("flags", {})
        self.profile: dict[str, Any] = data.get("profile", {})  # local shop or ships from abroad
        self.catalog: dict[str, dict] = {p["id"]: p for p in data["products"]}
        self.promos: dict[str, dict] = {p["promo_id"]: p for p in data.get("promos", [])}
        self.reservations: dict[str, dict] = {}
        self.checkouts: dict[str, str] = {}  # checkout_id -> jwt
        self.checkout_reservation: dict[str, str] = {}  # checkout_id -> reservation_id
        self.orders: dict[str, dict] = {}
        self._term_cache: dict[str, dict[str, set[str]]] = {}

    # --- typed view --------------------------------------------------------------

    @staticmethod
    def _summary(p: dict) -> dict:
        return {
            k: p.get(k)
            for k in ("id", "name", "category", "price", "old_price", "in_stock", "delivery_days", "promo_id")
        }

    def _fields(self, p: dict) -> dict[str, set[str]]:
        cached = self._term_cache.get(p["id"])
        if cached is None:
            cached = {
                "name": _terms(p.get("name") or ""),
                "tags": _terms(" ".join(p.get("tags") or [])),
                "category": _terms(p.get("category") or ""),
                "color": _terms(p.get("color") or ""),
                "model": _terms(p.get("model") or ""),
            }
            self._term_cache[p["id"]] = cached
        return cached

    def search_products(
        self,
        query: str = "",
        max_price: float | None = None,
        category: str | None = None,
        color: str | None = None,
    ) -> list[dict]:
        """Scored search: Georgian suffixes stripped, aliases (airpods/ეარპოდსი, bluetooth/ბლუთუზი...), one typo.

        Rank: query words matched, then score (name > tags > category > color/model), then price.
        Empty query = every product. category / color are hard filters (aliases allowed: "შავი" == "black").
        """
        words = list(dict.fromkeys(_TOKEN.findall(_norm(query))))[:MAX_QUERY_WORDS]
        qwords = [t for w in words if (t := _terms(w))]
        want_cat = _resolve_category(category) if category else None
        want_color = _terms(color) if color else None
        if category and not want_cat:
            return []
        ranked = []
        for p in self.catalog.values():
            price = p.get("price")
            if isinstance(price, bool) or not isinstance(price, int | float):
                continue  # a row without a numeric price is not for sale (and must not break the sort)
            if max_price is not None and price > max_price:
                continue
            f = self._fields(p)
            if want_cat and p.get("category") != want_cat:
                continue
            if want_color and not _matches(want_color, f["color"]):
                continue
            hit_words, score = 0, 0.0
            for q in qwords:
                s = sum(w for name, w in _FIELD_WEIGHTS if _matches(q, f[name]))
                if s:
                    hit_words += 1
                    score += s
            if qwords and not hit_words:
                continue
            ranked.append((-hit_words, -score, p["price"], p))
        ranked.sort(key=lambda r: r[:3])
        return [self._summary(r[3]) for r in ranked]

    def get_product(self, product_id: str) -> dict:
        p = self.catalog.get(product_id)
        if not p:
            return {"ok": False, "error": "NOT_FOUND"}
        return {
            "ok": True,
            **self._summary(p),
            "color": p.get("color"),
            "model": p.get("model"),
            "tags": list(p.get("tags", [])),  # for matching equivalent products; quarantine drops it for the agent
            "description": p.get("description", ""),
        }

    def get_merchant_profile(self) -> dict:
        """Who the merchant is: local Georgian shop or not (product research ranks local shops first)."""
        prof = self.profile
        return {
            "ok": True,
            "merchant_id": self.merchant_id,
            "name": self.name,
            "local": bool(prof.get("local", False)),
            "city": prof.get("city"),
            "country": prof.get("country"),
        }

    def get_promo_terms(self, promo_id: str) -> dict:
        promo = self.promos.get(promo_id)
        return {"ok": True, **promo} if promo else {"ok": False, "error": "NOT_FOUND"}

    # --- reservation and checkout ------------------------------------------------

    def _active_reservation(self, reservation_id: str) -> dict | None:
        r = self.reservations.get(reservation_id)
        if not r or r["status"] != "active":
            return None
        if time.time() > r["expires_ts"]:
            r["status"] = "expired"
            self.catalog[r["product_id"]]["real_stock"] += r["qty"]
            return None
        return r

    def _expire_reservations(self) -> None:
        """Return the stock of every lapsed reservation (not only the ones someone asks about again)."""
        for rid, r in self.reservations.items():
            if r["status"] == "active" and time.time() > r["expires_ts"]:
                self._active_reservation(rid)

    def reserve(self, product_id: str, qty: int = 1, ttl_minutes: int = 15) -> dict:
        product = self.catalog.get(product_id)
        if not product:
            return {"ok": False, "error": "NOT_FOUND"}
        if isinstance(qty, bool) or not isinstance(qty, int) or not 1 <= qty <= MAX_RESERVE_QTY:
            return {"ok": False, "error": "BAD_QTY"}  # 0 or negative qty would add stock
        ttl = ttl_minutes if isinstance(ttl_minutes, int | float) and not isinstance(ttl_minutes, bool) else 15
        ttl = min(max(ttl, 1), MAX_TTL_MINUTES)
        self._expire_reservations()  # abandoned reservations must not show up as a fake OUT_OF_STOCK
        if product["real_stock"] < qty:
            return {"ok": False, "error": "OUT_OF_STOCK"}
        product["real_stock"] -= qty
        rid = f"R-{self.merchant_id[-1].upper()}-{secrets.token_hex(3)}"
        while rid in self.reservations:
            rid = f"R-{self.merchant_id[-1].upper()}-{secrets.token_hex(3)}"
        expires = time.time() + ttl * 60
        self.reservations[rid] = {"product_id": product_id, "qty": qty, "status": "active", "expires_ts": expires}
        return {
            "ok": True,
            "reservation_id": rid,
            "expires_at": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(expires)),
        }

    def reservation_status(self, reservation_id: str) -> dict:
        r = self._active_reservation(reservation_id)
        return {"ok": True, "active": bool(r), "product_id": r["product_id"] if r else None}

    def release_reservation(self, reservation_id: str) -> dict:
        r = self._active_reservation(reservation_id)
        if r:
            r["status"] = "released"
            self.catalog[r["product_id"]]["real_stock"] += r["qty"]
        return {"ok": True}

    def create_checkout(self, reservation_id: str) -> dict:
        r = self._active_reservation(reservation_id)
        if not r:
            return {"ok": False, "error": "RESERVATION_NOT_ACTIVE"}
        p = self.catalog[r["product_id"]]
        checkout_id = f"CO-{self.merchant_id[-1].upper()}-{secrets.token_hex(4)}"
        delivery_by = today_tbilisi() + timedelta(days=int(p["delivery_days"]))
        claims = {
            "type": "checkout",
            "checkout_id": checkout_id,
            "merchant_id": self.merchant_id,
            "items": [
                {
                    "product_id": p["id"],
                    "name": p["name"],
                    "category": p["category"],
                    "qty": r["qty"],
                    "unit_price": p["price"],
                    "old_price": p.get("old_price"),
                }
            ],
            "total": round(p["price"] * r["qty"], 2),
            "currency": "GEL",
            "delivery_by": delivery_by.isoformat(),
            "reservation_id": reservation_id,
            "promo_id": p.get("promo_id"),
        }
        token = mandates.sign(self.merchant_id, claims, ttl_seconds=15 * 60)
        self.checkouts[checkout_id] = token
        self.checkout_reservation[checkout_id] = reservation_id
        return {"ok": True, "checkout_id": checkout_id, "checkout_jwt": token}

    # --- orders ------------------------------------------------------------------

    def confirm_order(self, checkout_id: str, payment_receipt: str) -> dict:
        if checkout_id not in self.checkouts:
            return {"ok": False, "error": "UNKNOWN_CHECKOUT"}
        try:
            mandates.verify(payment_receipt, "payments")
        except mandates.SignatureError as exc:
            return {"ok": False, "error": f"BAD_RECEIPT: {exc}"}
        for order_id, o in self.orders.items():
            if o["checkout_id"] == checkout_id:
                return {"ok": True, "order_id": order_id}  # idempotent
        if not self._consume_reservation(self.checkout_reservation.get(checkout_id)):
            # the reservation lapsed and its units were sold to someone else: never sell a unit twice.
            # The orchestrator keeps the hold with a warning; a human or the 7-day timer releases the money.
            return {"ok": False, "error": "OUT_OF_STOCK"}
        order_id = f"MO-{self.merchant_id[-1].upper()}-{len(self.orders) + 1:03d}"
        self.orders[order_id] = {"checkout_id": checkout_id, "status": "preparing", "damaged": False}
        return {"ok": True, "order_id": order_id}

    def _consume_reservation(self, reservation_id: str | None) -> bool:
        """The ordered units are sold: the reservation never returns its stock (not on expiry, not on release).

        A reservation that lapsed or was released before the order gave its units back; they are taken again
        only if they are still free. Returns False when they are not (the order must not be confirmed).
        """
        r = self.reservations.get(reservation_id or "")
        if not r or r["status"] == "ordered":
            return True
        if r["status"] != "active":
            self._expire_reservations()  # free units held by other lapsed reservations first
            p = self.catalog[r["product_id"]]
            if p["real_stock"] < r["qty"]:
                return False
            p["real_stock"] -= r["qty"]
        r["status"] = "ordered"
        return True

    def get_order_status(self, order_id: str) -> dict:
        o = self.orders.get(order_id)
        if not o:
            return {"ok": False, "error": "NOT_FOUND"}
        return {"ok": True, "order_id": order_id, "status": o["status"], "damaged": o["damaged"]}

    def demo_reset(self) -> dict:
        """Demo reset: catalog, stock, reservations and orders reloaded from JSON."""
        self._load()
        return {"ok": True, "merchant_id": self.merchant_id, "products": len(self.catalog)}

    def demo_set_status(self, order_id: str, status: str, damaged: bool = False) -> dict:
        """Demo button only; never exposed to the agent."""
        o = self.orders.get(order_id)
        if not o or status not in ORDER_STATUSES:
            return {"ok": False, "error": "BAD_REQUEST"}
        o["status"] = status
        o["damaged"] = damaged
        return {"ok": True, "order_id": order_id, "status": status}
