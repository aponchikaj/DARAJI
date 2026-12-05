"""AI-47: write (or check) the merchant MCP tool-schema pins.

    cd backend && uv run python -m scripts.pin_merchant_tools            # rewrite merchants/tool_pins.json
    cd backend && uv run python -m scripts.pin_merchant_tools --check    # exit 1 if server.py drifted from the pins
    cd backend && uv run python -m scripts.pin_merchant_tools --live     # also list_tools on the running servers

The pins come from the FastMCP server object in merchants/server.py (no network). --live connects to
MERCHANT_*_MCP_URL with the MCP client and compares what the running servers really list.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from daraji_backend.orchestrator import schema_pins


async def _live_hash(url: str) -> str:
    async with streamablehttp_client(url) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            return schema_pins.tool_schema_hash((await session.list_tools()).tools)


async def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="compare only, exit 1 on drift")
    ap.add_argument("--live", action="store_true", help="also compare the running merchant servers (implies --check)")
    args = ap.parse_args(argv)

    tools = await schema_pins.local_server_tools()
    doc = schema_pins.pins_document(tools)
    code = 0
    if args.check or args.live:
        pinned = schema_pins.load_pins()
        for mid, digest in doc["pins"].items():
            ok = pinned.get(mid) == digest
            print(f"{mid:<12} server.py {'matches' if ok else 'DRIFTED from'} pin {pinned.get(mid, '-')[:12]}")
            code |= 0 if ok else 1
        if args.live:
            from daraji_backend.config import settings

            for mid, url in settings.MERCHANT_URLS.items():
                try:
                    live = await _live_hash(url)
                except Exception as exc:  # noqa: BLE001
                    print(f"{mid:<12} {url} unreachable ({type(exc).__name__})")
                    continue
                ok = live == pinned.get(mid)
                print(f"{mid:<12} {url} {'matches' if ok else 'DRIFTED: ' + live[:12]}")
                code |= 0 if ok else 1
        if code:
            print(f"Regenerate after an intended change: {schema_pins.REGENERATE}")
        return code
    schema_pins.PINS_PATH.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {schema_pins.PINS_PATH} ({len(doc['tools'])} tools, sha256 {next(iter(doc['pins'].values()))[:12]})")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
