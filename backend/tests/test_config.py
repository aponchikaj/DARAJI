"""Settings: names from backend/.env.example, .env + .env.local, empty values fall back to defaults."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from daraji_backend.config import Settings

TEAM_KEYS = (
    "PAYMENT_MODE",
    "AUTO_APPROVE_LIMIT",
    "DATABASE_URL",
    "LLM_PROVIDER",
    "LLM_MODEL",
    "TBC_BASE_URL",
    "TBC_POLL_INTERVAL_SECONDS",
    "PUBLIC_BASE_URL",
    "FRONTEND_URL",
    "MERCHANT_B_MCP_URL",
    "LLM_FALLBACK_PROVIDER",
    "GROQ_API_KEY",
    "GROQ_MODEL",
    "LLM_FORCE_FALLBACK",
    "LLM_FAULT_INJECT",
    "LLM_CALL_TIMEOUT_S",
    "PAYMENTS_ENABLED",
    "MAX_SPEND_PER_HOUR",
)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for k in TEAM_KEYS:
        monkeypatch.delenv(k, raising=False)


def test_defaults():
    s = Settings(_env_file=None)
    assert s.PAYMENT_MODE == "emulator" and s.AUTO_APPROVE_LIMIT == 150 and s.HOLD_MAX_DAYS == 7
    assert s.DATABASE_URL == "postgresql://postgres:postgres@127.0.0.1:54322/postgres"  # local `supabase start`
    assert s.INSPECTOR_MIN_CONFIDENCE == 0.8 and s.PARTIAL_CAPTURE_DISCOUNT_PERCENT == 15
    assert s.TBC_EXPIRATION_MINUTES == 12 and s.AGENT_MAX_STEPS == 12


def test_env_overrides_default(monkeypatch):
    monkeypatch.setenv("AUTO_APPROVE_LIMIT", "99.5")
    monkeypatch.setenv("PAYMENT_MODE", "sandbox")
    s = Settings(_env_file=None)
    assert s.AUTO_APPROVE_LIMIT == 99.5 and s.PAYMENT_MODE == "sandbox"


def test_env_local_overrides_env(tmp_path):
    (tmp_path / ".env").write_text("TBC_BASE_URL=https://from-env\nLLM_PROVIDER=mock\n", encoding="utf-8")
    (tmp_path / ".env.local").write_text("TBC_BASE_URL=https://from-env-local\n", encoding="utf-8")
    s = Settings(_env_file=(tmp_path / ".env", tmp_path / ".env.local"))
    assert s.TBC_BASE_URL == "https://from-env-local" and s.LLM_PROVIDER == "mock"


def test_environment_wins_over_env_file(tmp_path, monkeypatch):
    env = tmp_path / ".env.local"
    env.write_text("TBC_POLL_INTERVAL_SECONDS=9\n", encoding="utf-8")
    monkeypatch.setenv("TBC_POLL_INTERVAL_SECONDS", "2")
    assert Settings(_env_file=env).TBC_POLL_INTERVAL_SECONDS == 2


def test_team_env_example_loads_as_is():
    """A fresh copy of .env.example (with empty LLM_PROVIDER=, LLM_MODEL=...) must start without errors."""
    from daraji_backend.config import BACKEND_DIR

    s = Settings(_env_file=BACKEND_DIR / ".env.example")
    assert (
        s.LLM_PROVIDER == "gemini"
        and s.llm_model == "gemini-3.5-flash-lite"
        and s.vision_model == "gemini-3.5-flash-lite"
    )
    assert s.cors_origins == ["http://localhost:5173"] and s.PAYMENT_MODE == "emulator"


@pytest.mark.parametrize(
    "key,value",
    [
        ("AUTO_APPROVE_LIMIT", "abc"),
        ("AUTO_REFUND_LIMIT", "-1"),
        ("PAYMENT_MODE", "tbc"),
        ("PARTIAL_CAPTURE_DISCOUNT_PERCENT", "150"),
        ("TBC_EXPIRATION_MINUTES", "30"),
        ("INSPECTOR_MIN_CONFIDENCE", "1.5"),
        ("LLM_FALLBACK_PROVIDER", "openai"),
        ("LLM_FAULT_INJECT", "503"),
        ("LLM_CALL_TIMEOUT_S", "0"),
        ("LLM_BREAKER_FAILURES", "0"),
        ("MAX_SPEND_PER_HOUR", "0"),
        ("MAX_SPEND_PER_DAY", "-5"),
    ],
)
def test_invalid_values_fail_at_startup(monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_merchant_urls_cors_and_trailing_slash(monkeypatch):
    monkeypatch.setenv("MERCHANT_B_MCP_URL", "http://m-b:9/mcp")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://x.trycloudflare.com/")
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:5173, http://127.0.0.1:5173")
    s = Settings(_env_file=None)
    assert s.MERCHANT_URLS == {
        "merchant_a": "http://localhost:8101/mcp",
        "merchant_b": "http://m-b:9/mcp",
        "merchant_c": "http://localhost:8103/mcp",
    }
    assert s.PUBLIC_BASE_URL == "https://x.trycloudflare.com"
    assert s.cors_origins == ["http://localhost:5173", "http://127.0.0.1:5173"]


def test_empty_values_fall_back(monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", "")
    monkeypatch.setenv("LLM_VISION_MODEL", "")
    s = Settings(_env_file=None)
    assert s.PUBLIC_BASE_URL == "http://localhost:8000" and s.vision_model == s.llm_model


@pytest.mark.parametrize(
    "provider,model,expected",
    [
        ("gemini", "", "gemini-3.5-flash-lite"),
        ("anthropic", "", "claude-opus-5"),
        ("gemini", "gemini-3.8-flash", "gemini-3.8-flash"),
    ],
)
def test_llm_model_default_per_provider(monkeypatch, provider, model, expected):
    monkeypatch.setenv("LLM_PROVIDER", provider)
    monkeypatch.setenv("LLM_MODEL", model)
    assert Settings(_env_file=None).llm_model == expected


def test_groq_backup_and_guardrail_defaults():
    s = Settings(_env_file=None)
    assert s.LLM_FALLBACK_PROVIDER == "" and s.GROQ_API_KEY == ""  # empty = no backup
    assert s.groq_model == "openai/gpt-oss-120b" and s.groq_vision_model == "qwen/qwen3.8-27b"
    assert s.groq_classifier_model == "openai/gpt-oss-20b"
    assert s.LLM_CALL_TIMEOUT_S == 20 and s.LLM_BREAKER_FAILURES == 3 and s.LLM_BREAKER_COOLDOWN_S == 30
    assert s.LLM_FORCE_FALLBACK is False and s.LLM_FAULT_INJECT == ""
    assert s.PAYMENTS_ENABLED is True and s.MAX_SPEND_PER_HOUR == 10000 and s.MAX_SPEND_PER_DAY == 20000


def test_groq_settings_load_from_env_local(tmp_path):
    (tmp_path / ".env.local").write_text(
        "LLM_FALLBACK_PROVIDER=groq\nGROQ_API_KEY=gsk_secret\nGROQ_MODEL=llama-3.3-70b-versatile\n"
        "LLM_FAULT_INJECT=timeout\nLLM_FORCE_FALLBACK=true\n",
        encoding="utf-8",
    )
    s = Settings(_env_file=tmp_path / ".env.local")
    assert s.LLM_FALLBACK_PROVIDER == "groq" and s.GROQ_API_KEY == "gsk_secret"
    assert s.groq_model == "llama-3.3-70b-versatile" and s.LLM_FAULT_INJECT == "timeout" and s.LLM_FORCE_FALLBACK
    assert "gsk_secret" not in repr(s) and "gsk_secret" not in str(s)  # keys never in repr / logs


def test_groq_as_primary_provider(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    s = Settings(_env_file=None)
    assert s.llm_model == "openai/gpt-oss-120b" and s.vision_model == "openai/gpt-oss-120b"


def test_env_example_has_no_backup_by_default():
    from daraji_backend.config import BACKEND_DIR

    s = Settings(_env_file=BACKEND_DIR / ".env.example")
    assert s.LLM_FALLBACK_PROVIDER == "" and s.GROQ_API_KEY == "" and s.LLM_FAULT_INJECT == ""
    assert s.PAYMENTS_ENABLED is True and s.LLM_CALL_TIMEOUT_S == 20
