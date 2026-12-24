"""Application factory for the AI-Powered Indian Tax Planning and Optimisation System."""

from __future__ import annotations

import logging
import os
import secrets
import sys
import tempfile
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Mapping, Type

from dotenv import load_dotenv
from flask import Flask, Response, render_template, request
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

# Load local .env variables BEFORE importing app.config so class attributes
# pick up OLLAMA_MODEL, SECRET_KEY, DATABASE_URL, etc. (never overrides OS env).
load_dotenv(override=False)

from app.config import BaseConfig, get_config
from app.extensions import db, init_extensions
from app.routes import register_blueprints
from app.utils.financial_year import (
    DEFAULT_FINANCIAL_YEAR,
    format_ay_label,
    format_fy_label,
    format_inr,
)


def _configure_logging(app: Flask) -> None:
    """Configure console and optional rotating file logging without duplicates."""
    log_level_name = str(app.config.get("LOG_LEVEL", "INFO")).upper()
    log_level = getattr(logging, log_level_name, logging.INFO)

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    app.logger.setLevel(log_level)
    app.logger.propagate = False

    # Avoid stacking duplicate handlers when create_app() is invoked repeatedly.
    if not any(
        isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler)
        for h in app.logger.handlers
    ):
        stream_handler = logging.StreamHandler()
        stream_handler.setLevel(log_level)
        stream_handler.setFormatter(formatter)
        app.logger.addHandler(stream_handler)

    if app.config.get("LOG_TO_FILE") and not app.testing:
        try:
            log_file = Path(app.instance_path) / "app.log"
            already_attached = any(
                isinstance(h, RotatingFileHandler)
                and Path(h.baseFilename).resolve() == log_file.resolve()
                for h in app.logger.handlers
            )
            if not already_attached:
                file_handler = RotatingFileHandler(
                    log_file,
                    maxBytes=1_048_576,  # 1 MiB
                    backupCount=3,
                    encoding="utf-8",
                )
                file_handler.setLevel(log_level)
                file_handler.setFormatter(formatter)
                app.logger.addHandler(file_handler)
        except OSError:
            # Read-only container/serverless filesystem — continue logging to stdout.
            pass


def _register_error_handlers(app: Flask) -> None:
    """Register safe, user-friendly HTTP error handlers."""

    def _render_error(template_name: str, status_code: int) -> tuple[str, int]:
        return render_template(f"errors/{template_name}"), status_code

    @app.errorhandler(400)
    def handle_bad_request(_error: HTTPException) -> tuple[str, int]:
        return _render_error("400.html", 400)

    @app.errorhandler(403)
    def handle_forbidden(_error: HTTPException) -> tuple[str, int]:
        return _render_error("403.html", 403)

    @app.errorhandler(404)
    def handle_not_found(_error: HTTPException) -> tuple[str, int]:
        return _render_error("404.html", 404)

    @app.errorhandler(500)
    def handle_internal_error(error: Exception) -> tuple[str, int]:
        db.session.rollback()
        app.logger.exception("Unhandled internal server error: %s", error)
        return _render_error("500.html", 500)


def _register_security_headers(app: Flask) -> None:
    """Attach defensive HTTP security headers and prevent caching private pages."""

    csp = (
        "default-src 'self'; "
        "script-src 'self' https://cdn.jsdelivr.net; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "img-src 'self' data:; "
        "connect-src 'self'; "
        "object-src 'none'; "
        "frame-ancestors 'none'; "
        "base-uri 'self';"
    )

    @app.after_request
    def _apply_headers(response: Response) -> Response:
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault(
            "Referrer-Policy", "strict-origin-when-cross-origin"
        )
        response.headers.setdefault(
            "Permissions-Policy", "geolocation=(), microphone=(self), camera=()"
        )
        response.headers.setdefault("Content-Security-Policy", csp)
        if app.config.get("ENABLE_HSTS") and not app.debug:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        # Prevent shared/proxy/browser caching of non-static private responses.
        if not request.path.startswith("/static/"):
            response.headers.setdefault("Cache-Control", "no-store, private")
        return response


def _is_serverless_env() -> bool:
    """Detect read-only serverless / edge runtimes (Vercel, Lambda, Cloudflare Workers)."""
    return bool(
        os.environ.get("VERCEL")
        or os.environ.get("AWS_LAMBDA_FUNCTION_NAME")
        or os.environ.get("CLOUDFLARE_WORKERS")
        or sys.platform == "emscripten"
    )


def _validate_security_config(app: Flask) -> None:
    """Ensure mandatory security configuration is present outside dev/testing."""
    env_name = app.config.get("ENV_NAME")
    secret_key = app.config.get("SECRET_KEY")
    if env_name in {"production", "staging"} and not secret_key:
        if _is_serverless_env():
            # Prevent 500 crash on initial serverless deploy before env vars are set.
            # Log clearly so operator configures a persistent SECRET_KEY in dashboard.
            app.config["SECRET_KEY"] = secrets.token_hex(32)
            app.logger.warning(
                "SECRET_KEY is not set in serverless environment; using ephemeral key. "
                "Set SECRET_KEY in platform environment variables for persistent sessions."
            )
            secret_key = app.config["SECRET_KEY"]
        else:
            raise RuntimeError(
                f"SECRET_KEY environment variable must be set when running in {env_name}."
            )
    if env_name in {"production", "staging"} and secret_key in {
        "replace-with-a-secure-random-hex-string",
        "change-me",
        "secret",
    }:
        raise RuntimeError(
            f"SECRET_KEY placeholder value is not allowed when running in {env_name}."
        )
    if env_name == "production" and app.debug:
        raise RuntimeError("DEBUG mode must be disabled in production.")
    if not secret_key:
        raise RuntimeError("SECRET_KEY is missing from application configuration.")


def _init_database(app: Flask) -> None:
    """Safely initialise database tables and apply non-destructive schema upgrades."""
    # Import models package so all SQLAlchemy models are registered before create_all().
    from app import models  # noqa: F401
    from app.db_migrations import ensure_users_schema
    from app.services.library_service import seed_default_library_resources

    with app.app_context():
        db.create_all()
        ensure_users_schema(db.engine)
        seed_default_library_resources()


def create_app(
    config_object: str | Type[BaseConfig] | None = None,
    config_overrides: Mapping[str, Any] | None = None,
) -> Flask:
    """Create and configure a Flask application instance.

    Args:
        config_object: Either an environment name (``development``, ``testing``,
            ``production``) or a configuration class inheriting from ``BaseConfig``.
        config_overrides: Optional mapping applied after the base configuration
            (useful for isolated test fixtures).

    Returns:
        Configured ``Flask`` application instance.
    """
    app = Flask(__name__, instance_relative_config=True)

    # Load selected configuration class.
    if isinstance(config_object, type) and issubclass(config_object, BaseConfig):
        cfg = config_object
    else:
        cfg = get_config(config_object)

    app.config.from_object(cfg)

    if config_overrides:
        app.config.update(config_overrides)

    # Serverless deployments (Vercel, Cloudflare Workers) have read-only project
    # directories; route instance storage/logs/reports to writable /tmp (or :memory: on edge).
    is_cf = bool(os.environ.get("CLOUDFLARE_WORKERS") or sys.platform == "emscripten")
    is_serverless = _is_serverless_env()
    if is_cf:
        app.config["LOG_TO_FILE"] = False
        if not app.config.get("TRUST_PROXY_COUNT"):
            app.config["TRUST_PROXY_COUNT"] = 1
        if config_overrides is None and "DATABASE_URL" not in os.environ:
            app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
        try:
            tmp_instance = Path(tempfile.gettempdir()) / "tax_planner_instance"
            tmp_instance.mkdir(parents=True, exist_ok=True)
            app.instance_path = str(tmp_instance)
            if not app.config.get("REPORTS_DIR"):
                tmp_reports = tmp_instance / "reports"
                tmp_reports.mkdir(parents=True, exist_ok=True)
                app.config["REPORTS_DIR"] = str(tmp_reports)
        except OSError:
            pass
    elif is_serverless:
        tmp_instance = Path(tempfile.gettempdir()) / "tax_planner_instance"
        tmp_instance.mkdir(parents=True, exist_ok=True)
        app.instance_path = str(tmp_instance)
        app.config["LOG_TO_FILE"] = False
        if not app.config.get("REPORTS_DIR"):
            tmp_reports = tmp_instance / "reports"
            tmp_reports.mkdir(parents=True, exist_ok=True)
            app.config["REPORTS_DIR"] = str(tmp_reports)
        if not app.config.get("TRUST_PROXY_COUNT"):
            app.config["TRUST_PROXY_COUNT"] = 1
    else:
        try:
            Path(app.instance_path).mkdir(parents=True, exist_ok=True)
        except OSError:
            tmp_instance = Path(tempfile.gettempdir()) / "tax_planner_instance"
            tmp_instance.mkdir(parents=True, exist_ok=True)
            app.instance_path = str(tmp_instance)
            app.config["LOG_TO_FILE"] = False

    # If using the default relative SQLite path and no override was given,
    # bind explicitly to Flask's resolved (writable) instance_path.
    if (
        config_overrides is None
        and not is_cf
        and app.config.get("ENV_NAME") != "testing"
        and "DATABASE_URL" not in os.environ
    ):
        db_file = Path(app.instance_path) / "tax_planner.db"
        app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_file.resolve().as_posix()}"

    _validate_security_config(app)
    proxy_count = int(app.config.get("TRUST_PROXY_COUNT", 0) or 0)
    if proxy_count > 0:
        app.wsgi_app = ProxyFix(  # type: ignore[assignment]
            app.wsgi_app,
            x_for=proxy_count,
            x_proto=proxy_count,
            x_host=proxy_count,
            x_prefix=proxy_count,
        )
    _configure_logging(app)
    init_extensions(app)
    _init_database(app)
    register_blueprints(app)
    _register_error_handlers(app)
    _register_security_headers(app)

    @app.context_processor
    def _inject_global_template_context() -> dict[str, Any]:
        return {
            "app_name": app.config.get("APP_NAME"),
            "app_env": app.config.get("ENV_NAME"),
            "default_fy": DEFAULT_FINANCIAL_YEAR,
        }

    # Register formatting filters for consistent Indian FY/AY and INR display.
    app.jinja_env.filters["inr"] = format_inr
    app.jinja_env.filters["fy_label"] = format_fy_label
    app.jinja_env.filters["ay_label"] = format_ay_label

    app.logger.info(
        "Application initialised (env=%s, debug=%s).",
        app.config.get("ENV_NAME"),
        app.debug,
    )
    return app
