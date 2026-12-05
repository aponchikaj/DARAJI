"""Merchant access: MCP client (real) or the core directly (tests)."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any, Protocol

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from daraji_backend.merchants.core import MerchantCore
from daraji_backend.orchestrator import schema_pins

log = logging.getLogger("daraji.merchant_client")
_UNSET: Any = object()


ERROR_MAX_CHARS = 200
# One deadline for a whole MCP call (connect, initialize, pin check, call_tool). Without it a shop that accepts the
# connection and never answers holds the caller for the SDK read timeouts (30 s per request, 300 s for a stream),
# often while the service lock is held (purchase, tick), which stalls every other order.
MERCHANT_CALL_TIMEOUT_S = 15.0


def _error(text: str) -> dict:
    """A merchant's error text reaches the agent and the UI: cap it and drop it when it fails the injection filter."""
    from daraji_backend.policy import injection

    text = text[:ERROR_MAX_CHARS]
    return {"ok": False, "error": text if injection.scan(text).clean else "TOOL_ERROR"}


def _answer(data: Any) -> dict:
    """Callers read merchant answers with .get(): a list, string or number would crash them (e.g. the gateway)."""
    return data if isinstance(data, dict) else {"ok": False, "error": "BAD_RESPONSE"}


class MerchantClient(Protocol):
    async def call(self, tool: str, args: dict[str, Any]) -> dict: ...


def merchant_id_for_url(url: str) -> str | None:
    from daraji_backend.config import settings

    return {u: mid for mid, u in settings.MERCHANT_URLS.items()}.get(url)


class McpMerchantClient:
    """New session per call: the server is stateless_http, which keeps this simple and robust.

    AI-47: on the first call to this merchant the client also lists the server's tools and compares their hash
    with the committed pin (orchestrator/schema_pins.py). MCP_SCHEMA_PIN=warn reports drift and calls through;
    enforce reports it and refuses this and every later call; off skips the check. A failed check (network) is
    retried on the next call.
    """

    call_timeout_s = MERCHANT_CALL_TIMEOUT_S

    def __init__(
        self,
        url: str,
        merchant_id: str | None = None,
        *,
        pin: str | None = _UNSET,
        mode: str | None = None,
        session_factory: Callable[[], AbstractAsyncContextManager[Any]] | None = None,
    ):
        self.url = url
        self.merchant_id = merchant_id or merchant_id_for_url(url) or url
        self.pin = schema_pins.load_pins().get(self.merchant_id) if pin is _UNSET else pin
        self._mode = mode
        self._session_factory = session_factory or self._default_session
        self.pin_checked = False
        self.drift: tuple[str | None, str] | None = None  # (expected, actual) once a mismatch was seen

    @property
    def mode(self) -> str:
        return self._mode or schema_pins.pin_mode()

    @asynccontextmanager
    async def _default_session(self) -> AsyncIterator[ClientSession]:
        async with streamablehttp_client(self.url) as (read, write, _):
            async with ClientSession(read, write) as session:
                yield session

    async def _check_pin(self, session: Any) -> None:
        listed = await session.list_tools()
        actual = schema_pins.tool_schema_hash(listed.tools)
        self.pin_checked = True
        if self.pin is None:
            log.warning("merchant %s has no tool-schema pin; run: %s", self.merchant_id, schema_pins.REGENERATE)
            if self.mode == "enforce":  # nothing to compare with: enforce fails closed (warn still trusts it)
                self.drift = (None, actual)
                schema_pins.report_drift(self.merchant_id, None, actual)
            return
        if actual != self.pin:
            self.drift = (self.pin, actual)
            schema_pins.report_drift(self.merchant_id, self.pin, actual)

    async def call(self, tool: str, args: dict[str, Any]) -> dict:
        mode = self.mode
        if self.drift and mode == "enforce":
            return dict(schema_pins.REFUSED)
        try:
            async with asyncio.timeout(self.call_timeout_s), self._session_factory() as session:
                await session.initialize()
                if mode != "off" and not self.pin_checked:
                    await self._check_pin(session)
                    if self.drift and mode == "enforce":
                        return dict(schema_pins.REFUSED)
                result = await session.call_tool(tool, args)
        except Exception as exc:  # merchant unreachable: return an error to the agent instead of crashing
            return _error(f"MERCHANT_UNAVAILABLE: {type(exc).__name__}: {exc}")
        if result.isError:
            text = next((c.text for c in result.content if getattr(c, "type", "") == "text"), "")
            return _error(text or "TOOL_ERROR")
        if result.structuredContent:
            data = result.structuredContent
            return _answer(data.get("result", data) if set(data) == {"result"} else data)
        text = next((c.text for c in result.content if getattr(c, "type", "") == "text"), "{}")
        try:
            return _answer(json.loads(text))
        except ValueError:  # not JSON: the merchant's text is not passed on
            return {"ok": False, "error": "BAD_RESPONSE"}


class LocalMerchantClient:
    def __init__(self, core: MerchantCore):
        self.core = core

    async def call(self, tool: str, args: dict[str, Any]) -> dict:
        if tool == "search_products":
            return {"ok": True, "merchant_id": self.core.merchant_id, "products": self.core.search_products(**args)}
        return getattr(self.core, tool)(**args)
