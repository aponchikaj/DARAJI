"""AI-74: every /api route has a tag and a summary, and the frontend API map lists every route."""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from daraji_backend.config import Settings
from daraji_backend.orchestrator.app import OPENAPI_TAGS, create_app

README = Path(__file__).resolve().parents[2] / "docs" / "plans" / "frontend" / "README.md"


@pytest.fixture(scope="module")
def spec() -> dict:
    # create_app only reads settings while building routes: no DB needed for the schema
    app = create_app(SimpleNamespace(s=Settings(_env_file=None)), None, run_background=False)
    return app.openapi()


def operations(spec: dict):
    for path, item in spec["paths"].items():
        for method, op in item.items():
            yield method.upper(), path, op


def test_every_operation_has_tag_and_summary(spec):
    missing = [f"{m} {p}" for m, p, op in operations(spec) if not op.get("tags") or not op.get("summary")]
    assert not missing, missing


def test_every_api_route_is_tagged_with_a_declared_tag(spec):
    declared = {t["name"] for t in OPENAPI_TAGS}
    assert {t["name"] for t in spec["tags"]} == declared
    used = {t for _, _, op in operations(spec) for t in op.get("tags", [])}
    assert used <= declared
    assert {"agent", "mandates", "orders", "llm", "admin", "demo", "payments", "ui"} <= used


def test_admin_and_demo_routes_carry_their_tags(spec):
    for m, p, op in operations(spec):
        if p.startswith("/api/admin/"):
            assert op["tags"] == ["admin"], (m, p)
        if p.startswith("/api/demo/"):
            assert op["tags"] == ["demo"], (m, p)


def normalize(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "{}", path)


def test_frontend_api_map_lists_every_api_route(spec):
    if not README.exists():
        pytest.skip("docs/plans/frontend/README.md is not in this checkout")
    text = README.read_text(encoding="utf-8")
    rows = re.findall(
        r"^\|\s*((?:GET|POST|DELETE|PATCH|PUT)(?:/(?:GET|POST|DELETE|PATCH|PUT))*)\s+`(/[^`?\s]*)", text, re.MULTILINE
    )
    documented = {(normalize(path), m) for methods, path in rows for m in methods.split("/")}
    actual = {(normalize(p), m) for m, p, _ in operations(spec) if p.startswith("/api/")}
    missing = sorted(actual - documented)
    assert not missing, missing
