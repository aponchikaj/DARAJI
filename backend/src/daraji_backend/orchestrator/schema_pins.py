"""AI-47: pinned SHA-256 of each merchant MCP server's tool schemas (rug-pull defense, MCP-02).

The orchestrator knows what each merchant's `list_tools` looked like when the pins were generated
(name, description, input schema of every tool). McpMerchantClient compares once per merchant, on the first
call. A different hash means someone changed the merchant's tools (a poisoned description, a new tool, a
widened argument):

    MCP_SCHEMA_PIN=warn     (default) audit `mcp_schema_drift` + log, calls go through (demo path unchanged)
    MCP_SCHEMA_PIN=enforce  audit + refuse every later call to that merchant (fail closed until restart);
                            a merchant with no pin is refused too (audit expected=None)
    MCP_SCHEMA_PIN=off      no check

Regenerate the pins after an intended change of a tool docstring or signature in merchants/server.py:

    cd backend && uv run python -m scripts.pin_merchant_tools          # rewrite merchants/tool_pins.json
    cd backend && uv run python -m scripts.pin_merchant_tools --check  # exit 1 on drift (CI)

tests/test_schema_pins.py fails when server.py changed without regenerating, so a forgotten re-pin shows up
in the test run instead of in the demo. Audit entries carry hashes and ids only, never tool description text
(it may be the injection).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

log = logging.getLogger("daraji.schema_pins")

PINS_PATH = Path(__file__).resolve().parents[1] / "merchants" / "tool_pins.json"
REGENERATE = "cd backend && uv run python -m scripts.pin_merchant_tools"
MERCHANT_IDS = ("merchant_a", "merchant_b", "merchant_c")
DRIFT_ACTION = "mcp_schema_drift"
REFUSED = {"ok": False, "error": "TOOL_SCHEMA_CHANGED"}


def _field(tool: Any, name: str) -> Any:
    return tool.get(name) if isinstance(tool, dict) else getattr(tool, name, None)


def canonical_tools(tools: Iterable[Any]) -> list[dict]:
    """[{name, description, inputSchema}] sorted by name. Accepts mcp.types.Tool objects or plain dicts."""
    out = [
        {
            "name": _field(t, "name"),
            "description": _field(t, "description") or "",
            "inputSchema": _field(t, "inputSchema") or {},
        }
        for t in tools
    ]
    return sorted(out, key=lambda t: t["name"] or "")


def tool_schema_hash(tools: Iterable[Any]) -> str:
    body = json.dumps(canonical_tools(tools), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(body.encode()).hexdigest()


def load_pins(path: Path | None = None) -> dict[str, str]:
    """merchant_id -> pinned hash. A missing or unreadable file gives {} (every merchant unpinned)."""
    try:
        data = json.loads((path or PINS_PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    pins = data.get("pins", {}) if isinstance(data, dict) else {}
    return {k: v for k, v in pins.items() if isinstance(v, str)}


async def local_server_tools() -> list[Any]:
    """The tools the merchant MCP server would list, from the FastMCP object itself (no network).

    One codebase serves every merchant (MERCHANT_ID only changes the server name and the catalog), so the
    tool schemas are the same for all of them.
    """
    os.environ.setdefault("MERCHANT_ID", "merchant_a")
    from daraji_backend.merchants.server import mcp

    return list(await mcp.list_tools())


async def local_server_hash() -> str:
    return tool_schema_hash(await local_server_tools())


def pins_document(tools: list[Any]) -> dict:
    digest = tool_schema_hash(tools)
    return {
        "comment": f"AI-47 merchant MCP tool-schema pins. Generated, do not edit: {REGENERATE}",
        "algorithm": "sha256 of canonical JSON [{name, description, inputSchema}] sorted by name",
        "tools": [t["name"] for t in canonical_tools(tools)],
        "pins": {mid: digest for mid in MERCHANT_IDS},
    }


# --- drift handler (wired by the orchestrator; default: log only) ---------------------------------------------

DriftHandler = Callable[[str, str | None, str], None]  # (merchant_id, expected, actual)
_handler: DriftHandler | None = None


def set_drift_handler(handler: DriftHandler | None) -> None:
    global _handler
    _handler = handler


def report_drift(merchant_id: str, expected: str | None, actual: str) -> None:
    """Never raises: a broken handler must not turn a schema check into a crash."""
    log.warning("MCP tool schema drift: merchant=%s expected=%s actual=%s", merchant_id, expected, actual)
    if _handler is None:
        return
    try:
        _handler(merchant_id, expected, actual)
    except Exception as exc:  # noqa: BLE001
        log.warning("mcp_schema_drift not recorded: %s", type(exc).__name__)


def make_drift_handler(audit: Any, blocked: set[str] | None = None, mode: str | None = None) -> DriftHandler:
    """Audit `mcp_schema_drift` (hashes only); in enforce mode also block the merchant for the session."""

    def handler(merchant_id: str, expected: str | None, actual: str) -> None:
        current = mode or pin_mode()
        audit.append(
            None,
            "policy",
            DRIFT_ACTION,
            {"merchant": merchant_id, "expected": expected, "actual": actual, "mode": current},
        )
        if blocked is not None and current == "enforce":
            blocked.add(merchant_id)

    return handler


def pin_mode() -> str:
    from daraji_backend.config import settings

    return getattr(settings, "MCP_SCHEMA_PIN", "warn")
