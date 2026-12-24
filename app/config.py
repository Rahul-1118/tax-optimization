"""Application configuration classes for all runtime environments.

Configuration values are loaded from environment variables (optionally via a
local ``.env`` file loaded before app creation). No production secrets are
hardcoded.
"""

from __future__ import annotations

import os
import secrets
from datetime import timedelta
from pathlib import Path
from typing import Type

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_INSTANCE_DIR = BASE_DIR / "instance"


def _sqlite_uri(db_path: Path) -> str:
    """Return a cross-platform SQLAlchemy SQLite URI using forward slashes."""
    return f"sqlite:///{db_path.resolve().as_posix()}"


def _parse_bool(value: str | None, default: bool = False) -> bool:
    """Parse common boolean environment variable strings safely."""
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _normalize_database_url(url: str | None) -> str | None:
    """Normalize legacy ``postgres://`` URIs for SQLAlchemy 2.x compatibility."""
    if not url:
        return None
    cleaned = url.strip()
    if cleaned.startswith("postgres://"):
        return "postgresql+psycopg://" + cleaned[len("postgres://") :]
    return cleaned


class BaseConfig:
    """Shared base configuration across all environments."""

    APP_NAME: str = "AI-Powered Indian Tax Planning and Optimisation System"
    ENV_NAME: str = "base"

    # Security defaults
    SECRET_KEY: str | None = os.environ.get("SECRET_KEY")
    WTF_CSRF_ENABLED: bool = True
    WTF_CSRF_TIME_LIMIT: int = 3600

    SESSION_COOKIE_HTTPONLY: bool = True
    SESSION_COOKIE_SAMESITE: str = "Lax"
    SESSION_COOKIE_SECURE: bool = False
    PERMANENT_SESSION_LIFETIME: timedelta = timedelta(
        minutes=int(os.environ.get("SESSION_LIFETIME_MINUTES", "60"))
    )

    REMEMBER_COOKIE_HTTPONLY: bool = True
    REMEMBER_COOKIE_SAMESITE: str = "Lax"
    REMEMBER_COOKIE_SECURE: bool = False
    REMEMBER_COOKIE_DURATION: timedelta = timedelta(days=7)

    # Reverse-proxy & transport hardening (opt-in behind trusted HTTPS proxy)
    ENABLE_HSTS: bool = _parse_bool(os.environ.get("ENABLE_HSTS"), default=False)
    TRUST_PROXY_COUNT: int = int(os.environ.get("TRUST_PROXY_COUNT", "0"))
    PREFERRED_URL_SCHEME: str = os.environ.get("PREFERRED_URL_SCHEME", "http")

    # Authentication & rate-limiting configuration
    LOGIN_RATE_LIMIT_MAX_ATTEMPTS: int = int(
        os.environ.get("LOGIN_RATE_LIMIT_MAX_ATTEMPTS", "5")
    )
    LOGIN_RATE_LIMIT_IP_MAX_ATTEMPTS: int = int(
        os.environ.get("LOGIN_RATE_LIMIT_IP_MAX_ATTEMPTS", "20")
    )
    LOGIN_RATE_LIMIT_WINDOW_SECONDS: int = int(
        os.environ.get("LOGIN_RATE_LIMIT_WINDOW_SECONDS", "300")
    )

    # Password reset email delivery (safely disabled unless SMTP_HOST is configured)
    PASSWORD_RESET_EMAIL_ENABLED: bool = _parse_bool(
        os.environ.get("PASSWORD_RESET_EMAIL_ENABLED"), default=False
    )
    SMTP_HOST: str = os.environ.get("SMTP_HOST", "").strip()
    SMTP_PORT: int = int(os.environ.get("SMTP_PORT", "587"))
    SMTP_USERNAME: str = os.environ.get("SMTP_USERNAME", "").strip()
    SMTP_PASSWORD: str = os.environ.get("SMTP_PASSWORD", "")
    SMTP_USE_TLS: bool = _parse_bool(os.environ.get("SMTP_USE_TLS"), default=True)
    SMTP_FROM_EMAIL: str = os.environ.get("SMTP_FROM_EMAIL", "").strip()

    # Optional Redis URL for shared multi-worker rate limiting
    REDIS_URL: str = os.environ.get("REDIS_URL", "").strip()

    # Optional Document Scanner OCR backend (Tesseract executable / pytesseract)
    TESSERACT_CMD: str = os.environ.get("TESSERACT_CMD", "").strip()
    UPLOAD_MAX_BYTES: int = int(os.environ.get("UPLOAD_MAX_BYTES", str(4 * 1024 * 1024)))

    # Pluggable AI Provider: ollama (default local) | groq | openai
    AI_PROVIDER: str = os.environ.get("AI_PROVIDER", "ollama").strip().lower()
    OLLAMA_BASE_URL: str = os.environ.get(
        "OLLAMA_BASE_URL", "http://127.0.0.1:11434"
    ).rstrip("/")
    OLLAMA_MODEL: str = os.environ.get("OLLAMA_MODEL", "llama3.2").strip()
    OLLAMA_TIMEOUT_SECONDS: int = int(os.environ.get("OLLAMA_TIMEOUT_SECONDS", "60"))
    GROQ_API_KEY: str = os.environ.get("GROQ_API_KEY", "").strip()
    GROQ_MODEL: str = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile").strip()
    GROQ_BASE_URL: str = os.environ.get(
        "GROQ_BASE_URL", "https://api.groq.com/openai/v1"
    ).rstrip("/")
    OPENAI_API_KEY: str = os.environ.get("OPENAI_API_KEY", "").strip()
    OPENAI_MODEL: str = os.environ.get("OPENAI_MODEL", "gpt-4o-mini").strip()
    OPENAI_BASE_URL: str = os.environ.get(
        "OPENAI_BASE_URL", "https://api.openai.com/v1"
    ).rstrip("/")
    CHAT_RATE_LIMIT_MAX_ATTEMPTS: int = int(
        os.environ.get("CHAT_RATE_LIMIT_MAX_ATTEMPTS", "20")
    )
    CHAT_RATE_LIMIT_WINDOW_SECONDS: int = int(
        os.environ.get("CHAT_RATE_LIMIT_WINDOW_SECONDS", "60")
    )
    CHAT_MAX_MESSAGE_LENGTH: int = int(
        os.environ.get("CHAT_MAX_MESSAGE_LENGTH", "2000")
    )

    MAX_CONTENT_LENGTH: int = 4 * 1024 * 1024  # 4 MiB safety cap

    # Database defaults (overridden per environment or via DATABASE_URL)
    SQLALCHEMY_DATABASE_URI: str = (
        _normalize_database_url(os.environ.get("DATABASE_URL"))
        or _sqlite_uri(DEFAULT_INSTANCE_DIR / "tax_planner.db")
    )
    REPORTS_DIR: str | None = os.environ.get("REPORTS_DIR") or None
    SQLALCHEMY_TRACK_MODIFICATIONS: bool = False
    SQLALCHEMY_ENGINE_OPTIONS: dict[str, object] = {
        "pool_pre_ping": True,
    }

    # Logging
    LOG_LEVEL: str = os.environ.get("LOG_LEVEL", "INFO").upper()
    LOG_TO_FILE: bool = _parse_bool(os.environ.get("LOG_TO_FILE"), default=True)

    # Debug / Testing flags
    DEBUG: bool = False
    TESTING: bool = False


class DevelopmentConfig(BaseConfig):
    """Local development configuration."""

    ENV_NAME: str = "development"
    DEBUG: bool = True
    LOG_LEVEL: str = os.environ.get("LOG_LEVEL", "DEBUG").upper()
    # Ephemeral per-process fallback when SECRET_KEY is not yet configured in .env.
    SECRET_KEY: str = os.environ.get("SECRET_KEY") or secrets.token_hex(32)


class TestingConfig(BaseConfig):
    """Automated test configuration using an isolated database."""

    ENV_NAME: str = "testing"
    TESTING: bool = True
    DEBUG: bool = False
    LOG_TO_FILE: bool = False
    LOG_LEVEL: str = "WARNING"
    SECRET_KEY: str = "test-only-ephemeral-key-not-for-production"
    # Default to an in-memory SQLite database; fixtures may override with a temp file.
    SQLALCHEMY_DATABASE_URI: str = "sqlite:///:memory:"


class StagingConfig(BaseConfig):
    """Pre-production staging configuration mirroring production security."""

    ENV_NAME: str = "staging"
    DEBUG: bool = False
    TESTING: bool = False
    LOG_LEVEL: str = os.environ.get("LOG_LEVEL", "INFO").upper()
    SESSION_COOKIE_SECURE: bool = True
    REMEMBER_COOKIE_SECURE: bool = True
    ENABLE_HSTS: bool = _parse_bool(os.environ.get("ENABLE_HSTS"), default=True)
    PREFERRED_URL_SCHEME: str = "https"


class ProductionConfig(BaseConfig):
    """Production configuration with strict security defaults."""

    ENV_NAME: str = "production"
    DEBUG: bool = False
    TESTING: bool = False
    LOG_LEVEL: str = os.environ.get("LOG_LEVEL", "INFO").upper()
    SESSION_COOKIE_SECURE: bool = True
    REMEMBER_COOKIE_SECURE: bool = True
    ENABLE_HSTS: bool = _parse_bool(os.environ.get("ENABLE_HSTS"), default=True)
    PREFERRED_URL_SCHEME: str = "https"


_CONFIG_MAP: dict[str, Type[BaseConfig]] = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "staging": StagingConfig,
    "production": ProductionConfig,
}


def get_config(config_name: str | None = None) -> Type[BaseConfig]:
    """Resolve and return the configuration class for the given environment name.

    Args:
        config_name: Environment identifier (``development``, ``testing``,
            ``staging``, or ``production``). Falls back to ``FLASK_ENV`` /
            ``APP_ENV`` and finally ``development``.

    Raises:
        ValueError: If ``config_name`` does not map to a known configuration.
    """
    resolved = (
        config_name
        or os.environ.get("FLASK_ENV")
        or os.environ.get("APP_ENV")
        or "development"
    ).strip().lower()

    if resolved not in _CONFIG_MAP:
        allowed = ", ".join(sorted(_CONFIG_MAP))
        raise ValueError(
            f"Unknown configuration name '{resolved}'. Expected one of: {allowed}."
        )
    return _CONFIG_MAP[resolved]
