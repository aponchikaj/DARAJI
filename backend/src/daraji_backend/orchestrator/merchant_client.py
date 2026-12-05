"""მაღაზიებთან კავშირი: MCP კლიენტი (რეალური) ან პირდაპირ core (ტესტები)."""
from __future__ import annotations

import json
from typing import Any, Protocol

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from daraji_backend.merchants.core import MerchantCore


class MerchantClient(Protocol):
    async def call(self, tool: str, args: dict[str, Any]) -> dict: ...


class McpMerchantClient:
    """ყოველ გამოძახებაზე ახალი სესია: სერვერი stateless_http-ია, ასე უფრო მარტივი და მდგრადია."""

    def __init__(self, url: str):
        self.url = url

    async def call(self, tool: str, args: dict[str, Any]) -> dict:
        try:
            async with streamablehttp_client(self.url) as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    result = await session.call_tool(tool, args)
        except Exception as exc:   # მაღაზია მიუწვდომელია: აგენტს ვუბრუნებთ შეცდომას, არ ვვარდებით
            return {"ok": False, "error": f"MERCHANT_UNAVAILABLE: {type(exc).__name__}: {exc}"}
        if result.isError:
            text = next((c.text for c in result.content if getattr(c, "type", "") == "text"), "")
            return {"ok": False, "error": text or "TOOL_ERROR"}
        if result.structuredContent:
            data = result.structuredContent
            return data.get("result", data) if set(data) == {"result"} else data
        text = next((c.text for c in result.content if getattr(c, "type", "") == "text"), "{}")
        return json.loads(text)


class LocalMerchantClient:
    def __init__(self, core: MerchantCore):
        self.core = core

    async def call(self, tool: str, args: dict[str, Any]) -> dict:
        if tool == "search_products":
            return {"ok": True, "merchant_id": self.core.merchant_id,
                    "products": self.core.search_products(**args)}
        return getattr(self.core, tool)(**args)
