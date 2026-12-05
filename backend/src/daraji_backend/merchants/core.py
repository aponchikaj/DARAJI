"""Merchant logic without MCP. Both merchants share this code and differ only by JSON and flags.

in_stock is what the merchant shows. Only reserve() knows real_stock.
"""

from __future__ import annotations

import json
import secrets
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from daraji_backend.ap2 import mandates

DATA_DIR = Path(__file__).resolve().parent / "data"
ORDER_STATUSES = ("preparing", "shipped", "delivered", "cancelled")


class MerchantCore:
    def __init__(self, merchant_id: str, data_path: Path | None = None):
        self.merchant_id = merchant_id
        self.data_path = data_path or DATA_DIR / f"{merchant_id}.json"
        self._load()

    def _load(self) -> None:
        data = json.loads(self.data_path.read_text(encoding="utf-8"))
        self.name: str = data["name"]
        self.flags: dict[str, Any] = data.get("flags", {})
        self.catalog: dict[str, dict] = {p["id"]: p for p in data["products"]}
        self.promos: dict[str, dict] = {p["promo_id"]: p for p in data.get("promos", [])}
        self.reservations: dict[str, dict] = {}
        self.checkouts: dict[str, str] = {}  # checkout_id -> jwt
        self.orders: dict[str, dict] = {}

    # --- typed view --------------------------------------------------------------

    @staticmethod
    def _summary(p: dict) -> dict:
        return {
            k: p.get(k)
            for k in ("id", "name", "category", "price", "old_price", "in_stock", "delivery_days", "promo_id")
        }

    def search_products(self, query: str = "", max_price: float | None = None) -> list[dict]:
        words = [w for w in query.lower().split() if len(w) > 2]
        out = []
        for p in self.catalog.values():
            hay = f"{p['name']} {p['category']} {' '.join(p.get('tags', []))}".lower()
            if words and not any(w in hay for w in words):
                continue
            if max_price is not None and p["price"] > max_price:
                continue
            out.append(self._summary(p))
        return out

    def get_product(self, product_id: str) -> dict:
        p = self.catalog.get(product_id)
        if not p:
            return {"ok": False, "error": "NOT_FOUND"}
        return {
            "ok": True,
            **self._summary(p),
            "color": p.get("color"),
            "model": p.get("model"),
            "description": p.get("description", ""),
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

    def reserve(self, product_id: str, qty: int = 1, ttl_minutes: int = 15) -> dict:
        product = self.catalog.get(product_id)
        if not product:
            return {"ok": False, "error": "NOT_FOUND"}
        if product["real_stock"] < qty:
            return {"ok": False, "error": "OUT_OF_STOCK"}
        product["real_stock"] -= qty
        rid = f"R-{self.merchant_id[-1].upper()}-{secrets.token_hex(3)}"
        expires = time.time() + ttl_minutes * 60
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
        delivery_by = date.today() + timedelta(days=int(p["delivery_days"]))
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
        order_id = f"MO-{self.merchant_id[-1].upper()}-{len(self.orders) + 1:03d}"
        self.orders[order_id] = {"checkout_id": checkout_id, "status": "preparing", "damaged": False}
        return {"ok": True, "order_id": order_id}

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
