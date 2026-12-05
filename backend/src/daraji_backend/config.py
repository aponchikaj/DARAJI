"""Settings (pydantic-settings). Precedence: environment > backend/.env.local > backend/.env > defaults.

Variable names follow backend/.env.example. Empty values (e.g. `LLM_PROVIDER=`) fall back to the default.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent
BACKEND_DIR = ROOT.parents[1]  # backend/: .env, .env.local, keys/, data/


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(BACKEND_DIR / ".env", BACKEND_DIR / ".env.local"),
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    # --- App
    APP_ENV: str = "development"
    API_PORT: int = 8000
    CORS_ORIGINS: str = "http://localhost:5173"  # comma-separated
    PUBLIC_BASE_URL: str = "http://localhost:8000"  # tunnel URL for the TBC callback
    FRONTEND_URL: str = "http://localhost:5173"  # where /ui/return sends the browser after TBC
    DEMO_RESET_ENABLED: bool = True  # POST /api/demo/reset; turn off outside demos

    # --- Database: PostgreSQL on Supabase
    DATABASE_URL: str = "postgresql://postgres:postgres@127.0.0.1:54322/postgres"
    DB_SCHEMA: str = "daraji"  # private: not exposed by the Supabase API (D07)
    SUPABASE_URL: str = "http://127.0.0.1:54321"
    SUPABASE_ANON_KEY: str = ""
    SUPABASE_SERVICE_ROLE_KEY: str = ""  # backend only
    SUPABASE_STORAGE_BUCKET: str = "inspection-photos"
    # Delivery photos: backend disk (PHOTO_DIR) or Cloudinary (private, type=authenticated, signed URLs only)
    PHOTO_STORE: Literal["local", "cloudinary"] = "local"
    CLOUDINARY_CLOUD_NAME: str = ""
    CLOUDINARY_API_KEY: str = ""
    CLOUDINARY_API_SECRET: str = ""  # backend only
    CLOUDINARY_FOLDER: str = "daraji/deliveries"

    # --- LLM
    LLM_PROVIDER: Literal["gemini", "anthropic", "mock"] = "gemini"
    LLM_API_KEY: str = ""
    LLM_MODEL: str = ""  # empty = provider default (gemini-3.5-flash-lite / claude-opus-5)
    LLM_VISION_MODEL: str = ""  # empty = the chat model
    LLM_TEMPERATURE: float | None = None  # Gemini: Inspector + classifier only. Claude: not sent (rejected)
    AGENT_MAX_STEPS: int = Field(12, gt=0)
    INJECTION_CLASSIFIER: bool = False  # injection filter layer 3 (extra LLM call, only tightens)

    # --- Merchants (MCP, streamable HTTP)
    MERCHANT_A_MCP_URL: str = "http://localhost:8101/mcp"
    MERCHANT_B_MCP_URL: str = "http://localhost:8102/mcp"

    # --- Payments: TBC Checkout
    PAYMENT_MODE: Literal["emulator", "sandbox"] = "emulator"
    TBC_BASE_URL: str = "http://localhost:8200"
    TBC_API_KEY: str = "emulator-key"
    TBC_CLIENT_ID: str = "emulator-client"
    TBC_CLIENT_SECRET: str = "emulator-secret"
    TBC_EXPIRATION_MINUTES: int = Field(12, ge=1, le=12)
    TBC_POLL_INTERVAL_SECONDS: float = Field(5, gt=0)

    # --- Escrow / settlement rules
    HOLD_MAX_DAYS: float = Field(7, gt=0)
    AUTO_CAPTURE_HOURS: float = Field(24, gt=0)
    INSPECTOR_MIN_CONFIDENCE: float = Field(0.8, ge=0, le=1)
    PARTIAL_CAPTURE_DISCOUNT_PERCENT: float = Field(15, gt=0, lt=100)
    AUTO_APPROVE_LIMIT: float = Field(150, gt=0)  # default mandate limit above which a human approves
    AUTO_REFUND_LIMIT: float = Field(300, gt=0)  # max amount released automatically on a clear defect

    # --- Local files
    KEY_DIR: str = str(BACKEND_DIR / "keys")
    PHOTO_DIR: str = str(BACKEND_DIR / "data" / "photos")

    @field_validator("PUBLIC_BASE_URL", "FRONTEND_URL")
    @classmethod
    def _strip_slash(cls, v: str) -> str:
        return v.rstrip("/")

    @property
    def MERCHANT_URLS(self) -> dict[str, str]:  # noqa: N802 (reads like the other settings)
        return {"merchant_a": self.MERCHANT_A_MCP_URL, "merchant_b": self.MERCHANT_B_MCP_URL}

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def llm_model(self) -> str:
        if self.LLM_MODEL:
            return self.LLM_MODEL
        return {"gemini": "gemini-3.5-flash-lite", "anthropic": "claude-opus-5"}.get(self.LLM_PROVIDER, "")

    @property
    def vision_model(self) -> str:
        return self.LLM_VISION_MODEL or self.llm_model


settings = Settings()
