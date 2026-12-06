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
    SUPABASE_URL: str = "http://127.0.0.1:54321"  # Supabase Auth: access tokens are verified against its JWKS
    SUPABASE_JWT_AUDIENCE: str = "authenticated"  # `aud` of a Supabase access token
    SUPABASE_JWT_ISSUER: str = ""  # empty = {SUPABASE_URL}/auth/v1
    SUPABASE_JWKS_CACHE_SECONDS: float = Field(300, gt=0)  # how long the fetched signing keys are reused
    SUPABASE_ANON_KEY: str = ""
    SUPABASE_SERVICE_ROLE_KEY: str = ""  # backend only
    # Delivery photos: backend disk (PHOTO_DIR) or Cloudinary (private, type=authenticated, signed URLs only)
    PHOTO_STORE: Literal["local", "cloudinary"] = "local"
    CLOUDINARY_CLOUD_NAME: str = ""
    CLOUDINARY_API_KEY: str = ""
    CLOUDINARY_API_SECRET: str = ""  # backend only
    CLOUDINARY_FOLDER: str = "daraji/deliveries"

    # --- LLM
    LLM_PROVIDER: Literal["gemini", "anthropic", "groq", "mock"] = "gemini"
    LLM_API_KEY: str = Field("", repr=False)
    LLM_MODEL: str = ""  # empty = provider default (gemini-3.5-flash-lite / claude-opus-5 / openai/gpt-oss-120b)
    LLM_VISION_MODEL: str = ""  # empty = the chat model
    LLM_TEMPERATURE: float | None = None  # Gemini: Inspector + classifier only. Claude: not sent (rejected)
    AGENT_MAX_STEPS: int = Field(12, gt=0)
    AGENT_PREPARE_CHECKOUT: bool = False  # AI-21: offer prepare_checkout instead of reserve + create_checkout
    AGENT_PLAN_COMMIT: bool = False  # AI-43: commit_plan after search; reads/reserves outside the plan refused
    SESSION_BUDGET_USD: float = Field(0, ge=0)  # estimated LLM spend per chat session; 0 = no limit (AI-54)
    INJECTION_CLASSIFIER: bool = False  # injection filter layer 3 (extra LLM call, only tightens)
    LLM_CALL_TIMEOUT_S: float = Field(20, gt=0)  # outer limit per LLM call, retries included; timeout = unavailable

    # --- LLM backup (Groq): used only when the primary is unavailable (429, 5xx, timeout, connection)
    LLM_FALLBACK_PROVIDER: Literal["", "groq"] = ""  # empty = no backup
    GROQ_API_KEY: str = Field("", repr=False)  # backend only, .env.local only
    GROQ_MODEL: str = ""  # empty = openai/gpt-oss-120b (chat / tool loop)
    GROQ_VISION_MODEL: str = ""  # empty = qwen/qwen3.8-27b (Inspector, max 3 images)
    GROQ_CLASSIFIER_MODEL: str = ""  # empty = openai/gpt-oss-20b (text-only JSON: injection classifier)
    LLM_BREAKER_FAILURES: int = Field(3, ge=1)  # consecutive outages before the primary is skipped
    LLM_BREAKER_COOLDOWN_S: float = Field(30, ge=0)  # how long the primary is skipped, then one probe call
    LLM_BOTH_DOWN_RETRY_S: float = Field(4.0, ge=0, le=30)  # both providers down: one wait, then one more round
    LLM_FORCE_FALLBACK: bool = False  # demo: every call goes to the backup
    LLM_FAULT_INJECT: Literal["", "429", "timeout", "500"] = ""  # demo/tests: the primary fails before calling out

    # --- Retrieval (AI-32..35): off by default; lexical search is the demo path
    SEARCH_MODE: Literal["lexical", "hybrid"] = "lexical"  # hybrid = trigram + vector + lexical, fused by RRF
    KB_ENABLED: bool = True  # answer_question tool over docs/kb (AI-35); false hides the tool
    EMBEDDING_MODEL: str = "gemini-embedding-001"  # Gemini key (LLM_API_KEY, LLM_PROVIDER=gemini) only
    EMBEDDING_DIMS: int = Field(768, gt=0)  # product_index / kb_chunk store halfvec(768)
    SEARCH_EMBED_TIMEOUT_S: float = Field(3, gt=0)  # embedding call limit; slower = lexical fallback

    # --- Merchants (MCP, streamable HTTP)
    MERCHANT_A_MCP_URL: str = "http://localhost:8101/mcp"
    MERCHANT_B_MCP_URL: str = "http://localhost:8102/mcp"
    MERCHANT_C_MCP_URL: str = "http://localhost:8103/mcp"
    # AI-47 tool-schema pins (merchants/tool_pins.json): warn = audit drift and call through, enforce = refuse
    MCP_SCHEMA_PIN: Literal["off", "warn", "enforce"] = "warn"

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
    INSPECTOR_SAMPLES: int = Field(3, ge=1, le=5)  # capture only when every sample says "fine"
    INSPECTOR_SECOND_MODEL: str = ""  # AI-62 second-opinion vision model (no backup behind it); empty = off
    LLM_VISION_FALLBACK: bool = True  # AI-08: false = an Inspector verdict from the Groq backup -> human review
    # Gemini tool loop thinking level; empty = model default (AI-19)
    LLM_CHAT_THINKING: Literal["", "minimal", "low", "medium", "high"] = "low"
    INTENT_PRICE_TOLERANCE_PCT: float = Field(15, ge=0)  # P12: max % above the cheapest matching offer
    SESSION_TTL_HOURS: float = Field(6, ge=0)  # idle chat sessions are dropped after this; 0 = never
    SESSION_RETENTION_DAYS: float = Field(7, ge=0)  # chat_sessions rows idle longer are deleted; 0 = keep forever
    PARTIAL_CAPTURE_DISCOUNT_PERCENT: float = Field(15, gt=0, lt=100)
    AUTO_APPROVE_LIMIT: float = Field(150, gt=0)  # default mandate limit above which a human approves
    AUTO_REFUND_LIMIT: float = Field(300, gt=0)  # max amount released automatically on a clear defect

    # --- Spending guardrails (read by the policy engine)
    PAYMENTS_ENABLED: bool = True  # kill switch: false = no new payment is created
    MAX_SPEND_PER_HOUR: float = Field(10000.0, gt=0)
    MAX_SPEND_PER_DAY: float = Field(20000.0, gt=0)

    # --- Operator access and abuse limits (AI-65, AI-66)
    ADMIN_TOKEN: str = Field("", repr=False)  # X-Admin-Token for /api/admin/* and /api/demo/*; empty = open (dev)
    CHAT_RATE_PER_SESSION: int = Field(10, ge=0)  # POST /api/chat messages per minute per session; 0 = off
    CHAT_RATE_PER_IP: int = Field(30, ge=0)  # POST /api/chat messages per minute per client address; 0 = off
    CONTACT_RATE_PER_IP: int = Field(5, ge=0)  # POST /api/contact messages per hour per client address; 0 = off

    # --- Audit anchoring and telemetry (AI-48, AI-55)
    AUDIT_CHECKPOINT_EVERY_S: float = Field(60, ge=0)  # signed audit head checkpoint interval; 0 = off
    OTEL_EXPORTER_OTLP_ENDPOINT: str = ""  # OTLP/HTTP collector base URL; empty = no tracing (default)
    OTEL_SERVICE_NAME: str = "daraji-backend"

    # --- Local files
    KEY_DIR: str = str(BACKEND_DIR / "keys")
    PHOTO_DIR: str = str(BACKEND_DIR / "data" / "photos")

    @field_validator("PUBLIC_BASE_URL", "FRONTEND_URL")
    @classmethod
    def _strip_slash(cls, v: str) -> str:
        return v.rstrip("/")

    @property
    def MERCHANT_URLS(self) -> dict[str, str]:  # noqa: N802 (reads like the other settings)
        return {
            "merchant_a": self.MERCHANT_A_MCP_URL,
            "merchant_b": self.MERCHANT_B_MCP_URL,
            "merchant_c": self.MERCHANT_C_MCP_URL,
        }

    @property
    def supabase_jwt_issuer(self) -> str:
        return self.SUPABASE_JWT_ISSUER or f"{self.SUPABASE_URL.rstrip('/')}/auth/v1"

    @property
    def supabase_jwks_url(self) -> str:
        return f"{self.SUPABASE_URL.rstrip('/')}/auth/v1/.well-known/jwks.json"

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def llm_model(self) -> str:
        if self.LLM_MODEL:
            return self.LLM_MODEL
        if self.LLM_PROVIDER == "groq":
            return self.groq_model
        return {"gemini": "gemini-3.5-flash-lite", "anthropic": "claude-opus-5"}.get(self.LLM_PROVIDER, "")

    @property
    def vision_model(self) -> str:
        return self.LLM_VISION_MODEL or self.llm_model

    @property
    def groq_model(self) -> str:
        return self.GROQ_MODEL or "openai/gpt-oss-120b"

    @property
    def groq_vision_model(self) -> str:
        return self.GROQ_VISION_MODEL or "qwen/qwen3.8-27b"

    @property
    def groq_classifier_model(self) -> str:
        return self.GROQ_CLASSIFIER_MODEL or "openai/gpt-oss-20b"


settings = Settings()
