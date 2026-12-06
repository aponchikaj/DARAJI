"""MCP server. One codebase, three ports:

    MERCHANT_ID=merchant_a uv run python -m daraji_backend.merchants.server   # 8101
    MERCHANT_ID=merchant_b uv run python -m daraji_backend.merchants.server   # 8102
    MERCHANT_ID=merchant_c uv run python -m daraji_backend.merchants.server   # 8103

Listens on http://localhost:<port>/mcp (streamable HTTP). Pinned to SDK v1: "mcp<2".
"""

from __future__ import annotations

import os

from mcp.server.fastmcp import FastMCP

from daraji_backend.merchants.core import MerchantCore

MERCHANT_ID = os.environ.get("MERCHANT_ID", "merchant_a")
PORTS = {"merchant_a": 8101, "merchant_b": 8102, "merchant_c": 8103}

core = MerchantCore(MERCHANT_ID)
mcp = FastMCP(
    MERCHANT_ID, port=int(os.environ.get("PORT", PORTS.get(MERCHANT_ID, 8101))), stateless_http=True, json_response=True
)


@mcp.tool()
def search_products(
    query: str = "", max_price: float | None = None, category: str | None = None, color: str | None = None
) -> dict:
    """Search the catalog (Georgian or English, plural/case forms and aliases understood), best match first.

    Optional filters: category (e.g. "headphones", "laptops", "phones"), color ("შავი"/"black", "თეთრი"/"white", ...).
    Returns id, name, category, price, old_price, in_stock, delivery_days, promo_id.
    """
    products = core.search_products(query, max_price, category=category, color=color)
    return {"ok": True, "merchant_id": MERCHANT_ID, "products": products}


@mcp.tool()
def get_product(product_id: str) -> dict:
    """Typed product fields + description (free text)."""
    return core.get_product(product_id)


@mcp.tool()
def get_merchant_profile() -> dict:
    """The merchant's profile: name, local (Georgian shop) or not, city, country."""
    return core.get_merchant_profile()


@mcp.tool()
def get_promo_terms(promo_id: str) -> dict:
    """Promo terms: cashback_percent, min_amount, eligible_cards, excluded_categories, valid_until, text."""
    return core.get_promo_terms(promo_id)


@mcp.tool()
def reserve(product_id: str, qty: int = 1, ttl_minutes: int = 15) -> dict:
    """Reserve a product. Returns reservation_id or the error OUT_OF_STOCK."""
    return core.reserve(product_id, qty, ttl_minutes)


@mcp.tool()
def reservation_status(reservation_id: str) -> dict:
    """Whether the reservation is active (P5)."""
    return core.reservation_status(reservation_id)


@mcp.tool()
def release_reservation(reservation_id: str) -> dict:
    """Release the reservation (after a failed payment)."""
    return core.release_reservation(reservation_id)


@mcp.tool()
def create_checkout(reservation_id: str) -> dict:
    """Return the merchant-signed checkout JWT."""
    return core.create_checkout(reservation_id)


@mcp.tool()
def confirm_order(checkout_id: str, payment_receipt: str) -> dict:
    """Create the order after the hold. payment_receipt is the adapter-signed JWT."""
    return core.confirm_order(checkout_id, payment_receipt)


@mcp.tool()
def get_order_status(order_id: str) -> dict:
    """preparing, shipped, delivered, cancelled."""
    return core.get_order_status(order_id)


@mcp.tool()
def demo_set_status(order_id: str, status: str, damaged: bool = False) -> dict:
    """Demo button: change the order status. Not exposed to the agent."""
    return core.demo_set_status(order_id, status, damaged)


@mcp.tool()
def demo_reset() -> dict:
    """Demo reset: stock and orders from scratch. Not exposed to the agent."""
    return core.demo_reset()


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
