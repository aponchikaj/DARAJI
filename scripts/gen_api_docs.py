#!/usr/bin/env python3
"""Regenerate docs/API.md from the backend's OpenAPI document.

Usage (repo root, backend running on :8000):
    python3 scripts/gen_api_docs.py                       # reads http://localhost:8000/openapi.json
    python3 scripts/gen_api_docs.py --file openapi.json   # or a saved copy
    python3 scripts/gen_api_docs.py --check               # exit 1 when docs/API.md is stale
    make api-docs

Standard library only. The OpenAPI document declares no security schemes, so the auth column comes from
AUTH_RULES below, which mirror the code: users/routes.py (current_user), users/admin_routes.py
(require_operator), orchestrator/app.py (require_admin = X-Admin-Token; optional_user on chat and mandates),
users/public_routes.py (optional_user on contact). Update AUTH_RULES when a route's dependency changes.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# (method or "*", path regex, auth). First match wins.
AUTH_RULES: list[tuple[str, str, str]] = [
    ("POST", r"^/api/admin/payments$", "admin-token"),
    ("*", r"^/api/demo/", "admin-token"),
    ("*", r"^/api/admin/", "operator"),
    ("*", r"^/api/me(/|$)", "user"),
    ("POST", r"^/api/chat$", "optional"),
    ("POST", r"^/api/mandates$", "optional"),
    ("POST", r"^/api/contact$", "optional"),
    ("*", r".*", "none"),
]

# Section order; tags not listed come after, alphabetically.
TAG_ORDER = [
    "health", "agent", "mandates", "orders", "payments", "audit", "llm", "account", "public", "admin", "demo", "ui",
]  # fmt: skip
METHOD_ORDER = {"get": 0, "post": 1, "put": 2, "patch": 3, "delete": 4}

TEMPLATE = Path(__file__).with_name("api_docs_header.md")


def auth_for(method: str, path: str) -> str:
    for m, pattern, auth in AUTH_RULES:
        if (m == "*" or m == method.upper()) and re.search(pattern, path):
            return auth
    return "none"


def load(args: argparse.Namespace) -> dict:
    if args.file:
        return json.loads(Path(args.file).read_text(encoding="utf-8"))
    try:
        with urllib.request.urlopen(args.url, timeout=10) as r:  # local dev URL
            return json.load(r)
    except OSError as exc:
        sys.exit(f"Cannot read {args.url}: {exc}\nStart the backend (make dev) or pass --file.")


def cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def render(spec: dict) -> str:
    groups: dict[str, list[tuple[str, str, str, str]]] = {}
    descriptions = {t["name"]: t.get("description", "") for t in spec.get("tags", [])}
    count = 0
    for path, ops in spec.get("paths", {}).items():
        for method, op in ops.items():
            if method not in METHOD_ORDER:
                continue
            count += 1
            tag = (op.get("tags") or ["other"])[0]
            summary = op.get("summary") or op.get("operationId", "")
            groups.setdefault(tag, []).append((method.upper(), path, auth_for(method, path), summary))

    header = TEMPLATE.read_text(encoding="utf-8")
    header = header.replace("@@COUNT@@", str(count)).replace("@@VERSION@@", spec.get("info", {}).get("version", "?"))
    order = [t for t in TAG_ORDER if t in groups] + sorted(t for t in groups if t not in TAG_ORDER)
    blocks = [header.rstrip()]
    for tag in order:
        blocks.append(f"### {tag}")
        if descriptions.get(tag):
            blocks.append(cell(descriptions[tag]))
        rows = sorted(groups[tag], key=lambda r: (r[1], METHOD_ORDER[r[0].lower()]))
        table = ["| Method | Path | Auth | Summary |", "| --- | --- | --- | --- |"]
        table += [f"| {m} | `{p}` | {a} | {cell(s)} |" for m, p, a, s in rows]
        blocks.append("\n".join(table))
    return "\n\n".join(blocks) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://localhost:8000/openapi.json")
    parser.add_argument("--file", help="read a saved openapi.json instead of --url")
    parser.add_argument("--out", default=str(ROOT / "docs" / "API.md"))
    parser.add_argument("--check", action="store_true", help="exit 1 if --out is not up to date (no write)")
    args = parser.parse_args()

    text = render(load(args))
    out = Path(args.out)
    if args.check:
        if not out.exists() or out.read_text(encoding="utf-8") != text:
            sys.exit(f"{out} is out of date: run `make api-docs`.")
        print(f"{out} is up to date")
        return
    out.write_text(text, encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
