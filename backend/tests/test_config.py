"""B02: pydantic-settings."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from daraji_backend.config import Settings


def test_defaults(monkeypatch):
    for k in ("PAYMENT_MODE", "AUTO_APPROVE_LIMIT", "DATABASE_URL"):
        monkeypatch.delenv(k, raising=False)
    s = Settings(_env_file=None)
    assert s.PAYMENT_MODE == "emulator"
    assert s.AUTO_APPROVE_LIMIT == 150 and s.HOLD_MAX_DAYS == 7
    assert s.DATABASE_URL.startswith("postgresql://")


def test_env_overrides_default(monkeypatch):
    monkeypatch.setenv("AUTO_APPROVE_LIMIT", "99.5")
    monkeypatch.setenv("PAYMENT_MODE", "tbc")
    s = Settings(_env_file=None)
    assert s.AUTO_APPROVE_LIMIT == 99.5 and s.PAYMENT_MODE == "tbc"


def test_env_file(tmp_path, monkeypatch):
    monkeypatch.delenv("TBC_BASE_URL", raising=False)
    env = tmp_path / ".env"
    env.write_text("TBC_BASE_URL=https://sandbox.example\nLLM_PROVIDER=mock  \nUNKNOWN_KEY=x\n", encoding="utf-8")
    s = Settings(_env_file=env)
    assert s.TBC_BASE_URL == "https://sandbox.example" and s.LLM_PROVIDER == "mock"


def test_environment_wins_over_env_file(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("POLL_SECONDS=9\n", encoding="utf-8")
    monkeypatch.setenv("POLL_SECONDS", "2")
    assert Settings(_env_file=env).POLL_SECONDS == 2


@pytest.mark.parametrize("key,value", [("AUTO_APPROVE_LIMIT", "abc"), ("AUTO_REFUND_LIMIT", "-1"),
                                       ("PAYMENT_MODE", "paypal"), ("MINOR_DISCOUNT_PCT", "150")])
def test_invalid_values_fail_at_startup(monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_merchant_urls_and_trailing_slash(monkeypatch):
    monkeypatch.setenv("MERCHANT_B_URL", "http://m-b:9/mcp")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://x.trycloudflare.com/")
    s = Settings(_env_file=None)
    assert s.MERCHANT_URLS == {"merchant_a": "http://localhost:8101/mcp", "merchant_b": "http://m-b:9/mcp"}
    assert s.PUBLIC_BASE_URL == "https://x.trycloudflare.com"


def test_empty_public_url_falls_back(monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", "")
    assert Settings(_env_file=None).PUBLIC_BASE_URL == "http://localhost:8000"
