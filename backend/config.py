"""Application settings, loaded from environment variables / backend/.env."""
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    APP_NAME: str = "CampusBite API"
    ENVIRONMENT: str = "development"  # development | production

    # --- Database (Supabase PostgreSQL) ---
    DATABASE_URL: str
    DB_SSLMODE: str = "prefer"  # use "require" for Supabase
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 5
    AUTO_CREATE_TABLES: bool = True  # Part 1 convenience; use Alembic later
    # Supabase exposes every public-schema table through its Data API using the public (anon) key. Row Level Security with NO
    # policies denies that API access entirely; the backend connects as the table owner, which bypasses RLS, so it is unaffected.
    ENABLE_RLS: bool = True

    # --- Auth ---
    JWT_SECRET_KEY: SecretStr
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    # --- CORS ---
    CORS_ORIGINS: str = "http://localhost:5500,http://127.0.0.1:5500"
    FRONTEND_URL: str = ""  # deployed frontend origin, e.g. https://campusbite.onrender.com (added to CORS_ORIGINS)

    # --- Logging ---
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: Literal["text", "json"] = "text"  # "json" is easier to search on hosted platforms
    LOG_FILE: str = ""  # optional rotating file; leave empty to log to stdout only (Render collects stdout)

    # --- Uploads / storage ---
    STORAGE_BACKEND: Literal["local", "supabase"] = "local"  # use "supabase" in production (local disk is ephemeral)
    UPLOAD_DIR: str = "uploads"  # local backend only
    MAX_UPLOAD_MB: int = 5
    SUPABASE_URL: str = ""  # https://<project-ref>.supabase.co
    SUPABASE_KEY: SecretStr = SecretStr("")  # service-role / secret key. SERVER-SIDE ONLY, never ship it to the browser
    SUPABASE_BUCKET: str = "campusbite-images"  # must be a PUBLIC bucket (created automatically if missing)
    STORAGE_TIMEOUT_SECONDS: float = 15.0

    # --- Gemini (My Order Insights) ---
    GEMINI_API_KEY: SecretStr = SecretStr("")
    GEMINI_MODEL: str = "gemini-3.8-flash"  # check https://ai.google.dev/gemini-api/docs/models for current names
    GEMINI_FALLBACK_MODEL: str = ""  # tried once if the primary model is unavailable (404/429/5xx)
    GEMINI_API_BASE_URL: str = "https://generativelanguage.googleapis.com"
    GEMINI_TIMEOUT_SECONDS: float = 20.0
    GEMINI_MAX_OUTPUT_TOKENS: int = 1200
    INSIGHTS_CACHE_MINUTES: int = 30  # reuse a successful AI answer while the customer's data is unchanged
    INSIGHTS_ERROR_BACKOFF_SECONDS: int = 120  # don't hammer Gemini after a failure/429

    # --- Background reminders ---
    REMINDERS_ENABLED: bool = True
    REMINDER_AFTER_MINUTES: int = 10  # PENDING (paid) order with no update for this long -> remind the restaurant owner
    REMINDER_CHECK_INTERVAL_SECONDS: int = 60

    # --- Ordering (Part 2) ---
    DELIVERY_FEE: Decimal = Decimal("20.00")
    FREE_DELIVERY_ABOVE: Decimal = Decimal("500.00")  # subtotal at/above which delivery is free
    TAX_RATE_PERCENT: Decimal = Decimal("5")
    MAX_ITEM_QUANTITY: int = 20  # per item per cart
    REFUND_WINDOW_DAYS: int = 7
    APP_TIMEZONE: str = "Asia/Kolkata"  # used for date filters and "today" stats
    # Simulated payment gateway. MUST be replaced by a real provider (and this set to
    # false) before going live: anyone could otherwise mark their own order as paid.
    DUMMY_PAYMENTS_ENABLED: bool = True

    # --- Rate limiting (slowapi syntax) ---
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_DEFAULT: str = "120/minute"
    RATE_LIMIT_LOGIN: str = "10/minute"
    RATE_LIMIT_REGISTER: str = "5/minute"
    RATE_LIMIT_ORDER: str = "20/minute"
    RATE_LIMIT_PAYMENT: str = "20/minute"
    RATE_LIMIT_UPLOAD: str = "20/minute"
    RATE_LIMIT_INSIGHTS: str = "6/minute"

    @field_validator("DATABASE_URL")
    @classmethod
    def normalize_database_url(cls, v: str) -> str:
        v = v.strip()
        if v.startswith("postgres://"):
            v = "postgresql://" + v[len("postgres://"):]
        if v.startswith("postgresql://"):
            v = "postgresql+psycopg2://" + v[len("postgresql://"):]
        return v

    @field_validator("JWT_SECRET_KEY")
    @classmethod
    def secret_must_be_strong(cls, v: SecretStr) -> SecretStr:
        raw = v.get_secret_value()
        if len(raw) < 32 or raw.upper().startswith("REPLACE_ME"):
            raise ValueError(
                "JWT_SECRET_KEY must be a random string of at least 32 characters. "
                "Generate one: python -c \"import secrets; print(secrets.token_urlsafe(64))\""
            )
        return v

    @property
    def cors_origins_list(self) -> list[str]:
        origins = [o.strip().rstrip("/") for o in self.CORS_ORIGINS.split(",") if o.strip()]
        if self.FRONTEND_URL.strip():
            origins.append(self.FRONTEND_URL.strip().rstrip("/"))
        return list(dict.fromkeys(origins))  # de-duplicated, order kept

    @property
    def gemini_configured(self) -> bool:
        return bool(self.GEMINI_API_KEY.get_secret_value().strip())

    @property
    def supabase_configured(self) -> bool:
        return bool(self.SUPABASE_URL.strip() and self.SUPABASE_KEY.get_secret_value().strip())

    def production_problems(self) -> tuple[list[str], list[str]]:
        """(errors, warnings) for a production deployment. Errors stop the app from starting."""
        errors, warnings = [], []
        if self.STORAGE_BACKEND == "supabase" and not self.supabase_configured:
            errors.append("STORAGE_BACKEND=supabase requires SUPABASE_URL and SUPABASE_KEY")
        if not self.is_production:
            return errors, warnings
        if not self.FRONTEND_URL.strip():
            errors.append("FRONTEND_URL must be set in production (it is added to the CORS allow-list)")
        elif not self.FRONTEND_URL.startswith("https://"):
            warnings.append("FRONTEND_URL is not https://")
        if self.DB_SSLMODE in ("disable", "allow", "prefer"):
            warnings.append(f"DB_SSLMODE={self.DB_SSLMODE}: use 'require' for Supabase")
        if self.STORAGE_BACKEND == "local":
            warnings.append("STORAGE_BACKEND=local: uploaded images are lost on every redeploy/restart on hosts with ephemeral disks; use supabase")
        if not self.gemini_configured:
            warnings.append("GEMINI_API_KEY is empty: My Order Insights will use the rules-based fallback only")
        if self.DUMMY_PAYMENTS_ENABLED:
            warnings.append("DUMMY_PAYMENTS_ENABLED=true: payments are simulated (no real money moves). Fine for a demo, not for real customers")
        return errors, warnings

    @property
    def upload_path(self) -> Path:
        p = Path(self.UPLOAD_DIR)
        return p if p.is_absolute() else BASE_DIR / p

    @property
    def max_upload_bytes(self) -> int:
        return self.MAX_UPLOAD_MB * 1024 * 1024

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.lower() == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
