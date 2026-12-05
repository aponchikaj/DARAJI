"""გარემოს ცვლადები (pydantic-settings). წყარო: გარემო > .env > ნაგულისხმევი."""
from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent
BACKEND_DIR = ROOT.parents[1]                 # backend/: .env, .env.local, keys/, data/


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(BACKEND_DIR / ".env", BACKEND_DIR / ".env.local"), env_file_encoding="utf-8", extra="ignore")

    PAYMENT_MODE: Literal["emulator", "tbc"] = "emulator"
    TBC_BASE_URL: str = "http://localhost:8200"
    TBC_API_KEY: str = "emulator-key"
    TBC_CLIENT_ID: str = "emulator-client"
    TBC_CLIENT_SECRET: str = "emulator-secret"
    PUBLIC_BASE_URL: str = "http://localhost:8000"
    FRONTEND_URL: str = ""                      # TBC-დან დაბრუნება აქ (Vite: http://localhost:5173); ცარიელი = ბექის /
    DEMO_RESET_ENABLED: bool = True             # POST /api/demo/reset; production-ზე გამორთე

    LLM_PROVIDER: Literal["anthropic", "mock"] = "anthropic"
    LLM_API_KEY: str = ""
    LLM_MODEL: str = "claude-opus-5"
    INJECTION_CLASSIFIER: bool = False          # ფილტრის მე-3 ფენა (LLM), მხოლოდ ამკაცრებს

    # Supabase: Settings → Database → Connection string (URI), ?sslmode=require
    DATABASE_URL: str = "postgresql://postgres:postgres@localhost:5432/daraji"
    DB_SCHEMA: str = "public"

    AUTO_APPROVE_LIMIT: float = Field(150, gt=0)
    AUTO_REFUND_LIMIT: float = Field(300, gt=0)
    HOLD_MAX_DAYS: float = Field(7, gt=0)
    AUTO_CAPTURE_HOURS: float = Field(24, gt=0)
    MINOR_DISCOUNT_PCT: float = Field(15, gt=0, lt=100)
    POLL_SECONDS: float = Field(5, gt=0)
    PAYMENT_TIMEOUT_MINUTES: float = Field(12, gt=0)

    MERCHANT_A_URL: str = "http://localhost:8101/mcp"
    MERCHANT_B_URL: str = "http://localhost:8102/mcp"

    KEY_DIR: str = str(BACKEND_DIR / "keys")
    PHOTO_DIR: str = str(BACKEND_DIR / "data" / "photos")

    @property
    def MERCHANT_URLS(self) -> dict[str, str]:
        return {"merchant_a": self.MERCHANT_A_URL, "merchant_b": self.MERCHANT_B_URL}

    def model_post_init(self, _ctx) -> None:
        self.PUBLIC_BASE_URL = (self.PUBLIC_BASE_URL or "http://localhost:8000").rstrip("/")
        self.FRONTEND_URL = self.FRONTEND_URL.rstrip("/")


settings = Settings()
