"""Backend configuration settings for Gokula MilkFlow."""

from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Authoritative milk price setting (Rs 56.00 per litre in integer paise)
MILK_PRICE_PER_LITRE_PAISE: int = 5600
BUSINESS_TIMEZONE_NAME: str = "Asia/Kolkata"
BUSINESS_TIMEZONE = ZoneInfo(BUSINESS_TIMEZONE_NAME)

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = Path(__file__).resolve().parents[1]

MIN_JWT_SECRET_LENGTH = 32
PLACEHOLDER_JWT_SECRETS = {
    "",
    "replace-with-a-strong-random-secret",
    "changeme",
    "change-me",
    "secret",
    "your-secret-key",
    "supersecret",
    "jwt-secret",
}


def normalize_database_url(url: str) -> str:
    """Normalize PostgreSQL URLs to use the psycopg v3 SQLAlchemy dialect."""
    cleaned = url.strip()
    if cleaned.startswith("postgres://"):
        return "postgresql+psycopg://" + cleaned[len("postgres://") :]
    if cleaned.startswith("postgresql://"):
        return "postgresql+psycopg://" + cleaned[len("postgresql://") :]
    return cleaned


def validate_jwt_secret(secret: str) -> str:
    """Ensure JWT_SECRET_KEY is configured with a strong non-placeholder secret."""
    cleaned = (secret or "").strip()
    lowered = cleaned.lower()
    if (
        not cleaned
        or lowered in PLACEHOLDER_JWT_SECRETS
        or lowered.startswith("replace-with-")
        or len(cleaned) < MIN_JWT_SECRET_LENGTH
    ):
        raise RuntimeError(
            "JWT_SECRET_KEY must be set to a strong random secret (>= 32 characters) "
            "and must not be a placeholder value."
        )
    return cleaned


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env files."""

    database_url: str = ""
    jwt_secret_key: str = Field(
        default="",
        validation_alias=AliasChoices("JWT_SECRET", "JWT_SECRET_KEY"),
    )
    jwt_algorithm: str = "HS256"
    jwt_expire_hours: int = 24
    cors_origins: str = "http://localhost:5173"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    gemini_timeout_seconds: float = Field(default=60.0, gt=0)

    model_config = SettingsConfigDict(
        env_file=(str(ROOT_DIR / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def normalized_database_url(self) -> str:
        return normalize_database_url(self.database_url) if self.database_url else ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
