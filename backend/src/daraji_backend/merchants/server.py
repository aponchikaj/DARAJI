"""MCP სერვერი. ერთი კოდი, ორი პორტი:

    MERCHANT_ID=merchant_a python -m merchants.server   # 8101
    MERCHANT_ID=merchant_b python -m merchants.server   # 8102

ისმენს http://localhost:<port>/mcp-ზე (streamable HTTP). SDK v1-ზეა მიმაგრებული: pip install "mcp<2".
"""
from __future__ import annotations

import os
from typing import Optional

from mcp.server.fastmcp import FastMCP

from daraji_backend.merchants.core import MerchantCore

MERCHANT_ID = os.environ.get("MERCHANT_ID", "merchant_a")
PORTS = {"merchant_a": 8101, "merchant_b": 8102}

core = MerchantCore(MERCHANT_ID)
mcp = FastMCP(MERCHANT_ID, port=int(os.environ.get("PORT", PORTS.get(MERCHANT_ID, 8101))),
              stateless_http=True, json_response=True)


@mcp.tool()
def search_products(query: str = "", max_price: Optional[float] = None) -> dict:
    """ეძებს კატალოგში. აბრუნებს სიას: id, name, price, old_price, in_stock, delivery_days."""
    return {"ok": True, "merchant_id": MERCHANT_ID, "products": core.search_products(query, max_price)}


@mcp.tool()
def get_product(product_id: str) -> dict:
    """პროდუქტის სტრუქტურირებული ველები + description (თავისუფალი ტექსტი)."""
    return core.get_product(product_id)


@mcp.tool()
def get_promo_terms(promo_id: str) -> dict:
    """აქციის პირობები: cashback_percent, min_amount, eligible_cards, excluded_categories, valid_until, text."""
    return core.get_promo_terms(promo_id)


@mcp.tool()
def reserve(product_id: str, qty: int = 1, ttl_minutes: int = 15) -> dict:
    """ჯავშნის პროდუქტს. აბრუნებს reservation_id-ს ან შეცდომას OUT_OF_STOCK."""
    return core.reserve(product_id, qty, ttl_minutes)


@mcp.tool()
def reservation_status(reservation_id: str) -> dict:
    """აქტიურია თუ არა დაჯავშნა (P5)."""
    return core.reservation_status(reservation_id)


@mcp.tool()
def release_reservation(reservation_id: str) -> dict:
    """ათავისუფლებს დაჯავშნას (გადახდის ჩავარდნისას)."""
    return core.release_reservation(reservation_id)


@mcp.tool()
def create_checkout(reservation_id: str) -> dict:
    """აბრუნებს მაღაზიის ხელმოწერილ Checkout JWT-ს."""
    return core.create_checkout(reservation_id)


@mcp.tool()
def confirm_order(checkout_id: str, payment_receipt: str) -> dict:
    """ბლოკის შემდეგ ქმნის შეკვეთას. payment_receipt ადაპტერის ხელმოწერილი JWT-ია."""
    return core.confirm_order(checkout_id, payment_receipt)


@mcp.tool()
def get_order_status(order_id: str) -> dict:
    """preparing, shipped, delivered, cancelled."""
    return core.get_order_status(order_id)


@mcp.tool()
def demo_set_status(order_id: str, status: str, damaged: bool = False) -> dict:
    """დემოს ღილაკი: შეკვეთის სტატუსის შეცვლა. აგენტს არ მიეწოდება."""
    return core.demo_set_status(order_id, status, damaged)


@mcp.tool()
def demo_reset() -> dict:
    """დემოს reset: მარაგი და შეკვეთები თავიდან. აგენტს არ მიეწოდება."""
    return core.demo_reset()


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
