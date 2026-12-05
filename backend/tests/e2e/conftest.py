"""E2E fixtures: one real stack (run.sh) per test module, torn down and checked for leftovers afterwards.

Opt-in (they start 5 processes on fixed ports): `E2E=1 uv run pytest` or `uv run pytest tests/e2e`.
Skipped cleanly when a port is busy (a dev stack is running) or Postgres is unreachable.
"""

from __future__ import annotations

import os

import pytest

from tests.conftest import TEST_DATABASE_URL
from tests.e2e.harness import Stack, busy_ports


def _selected(config: pytest.Config) -> bool:
    return os.environ.get("E2E") == "1" or any("e2e" in str(a) for a in config.args)


def _make_stack(request, tmp_path_factory, **env):
    if not _selected(request.config):
        pytest.skip("e2e: opt-in (E2E=1 or pass tests/e2e)")
    request.getfixturevalue("_migrations_applied")  # skips without Postgres
    if busy := busy_ports():
        pytest.skip(f"e2e: ports busy {busy} (stop the dev stack first)")
    stack = Stack(tmp_path_factory.mktemp("e2e"), TEST_DATABASE_URL, **env)
    stack.start()
    return stack


def _teardown(stack: Stack) -> None:
    problems = stack.stop()
    stack.close()
    stack.drop_schemas()
    assert not problems, f"teardown left things behind: {problems}"


@pytest.fixture(scope="module")
def stack(request, tmp_path_factory):
    s = _make_stack(request, tmp_path_factory)
    yield s
    _teardown(s)


ADMIN = "e2e-admin-token"


@pytest.fixture(scope="module")
def admin_stack(request, tmp_path_factory):
    s = _make_stack(request, tmp_path_factory, ADMIN_TOKEN=ADMIN)
    yield s
    _teardown(s)
