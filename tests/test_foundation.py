"""Phase 1 foundation tests covering factory, config, database, routes, assets, and errors."""

from __future__ import annotations

import pytest
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import text

from app import create_app
from app.config import DevelopmentConfig, ProductionConfig, TestingConfig, get_config
from app.extensions import db


def test_app_initialises_successfully(app: Flask) -> None:
    """Flask app initialises with expected extensions and metadata."""
    assert app is not None
    assert isinstance(app, Flask)
    assert "sqlalchemy" in app.extensions
    assert "csrf" in app.extensions
    assert app.login_manager is not None


def test_application_factory_creates_isolated_instances(tmp_path) -> None:
    """Application factory produces independent instances with distinct configs."""
    db_a = tmp_path / "a.db"
    db_b = tmp_path / "b.db"
    app_a = create_app(
        "testing",
        config_overrides={"SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_a.as_posix()}"},
    )
    app_b = create_app(
        "testing",
        config_overrides={"SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_b.as_posix()}"},
    )

    assert app_a is not app_b
    assert app_a.config["SQLALCHEMY_DATABASE_URI"] != app_b.config["SQLALCHEMY_DATABASE_URI"]


def test_configuration_loading_and_validation() -> None:
    """Environment configuration resolution separates dev, testing, and production."""
    assert get_config("development") is DevelopmentConfig
    assert get_config("testing") is TestingConfig
    assert get_config("production") is ProductionConfig
    assert DevelopmentConfig.DEBUG is True
    assert TestingConfig.TESTING is True
    assert ProductionConfig.DEBUG is False
    assert ProductionConfig.SESSION_COOKIE_SECURE is True

    with pytest.raises(ValueError):
        get_config("nonexistent-env")


def test_production_requires_secret_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Production configuration refuses to boot when SECRET_KEY is unset."""
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.setattr(ProductionConfig, "SECRET_KEY", None)
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app("production")


def test_database_connection_and_foreign_keys_enabled(app: Flask) -> None:
    """SQLite database connects cleanly and enforces foreign-key constraints."""
    with app.app_context():
        result = db.session.execute(text("SELECT 1")).scalar()
        assert result == 1

        fk_enabled = db.session.execute(text("PRAGMA foreign_keys")).scalar()
        assert fk_enabled == 1

    # Confirm test database is isolated and not pointing at instance/tax_planner.db
    assert "tax_planner.db" not in app.config["SQLALCHEMY_DATABASE_URI"].replace(
        "test_tax_planner.db", ""
    )


def test_main_route_and_template_render(client: FlaskClient) -> None:
    """Landing route renders HTML template with expected structure and security headers."""
    response = client.get("/")
    assert response.status_code == 200
    body = response.get_data(as_text=True)

    assert "AI-Powered Indian Tax Planning and Optimisation System" in body
    assert 'name="csrf-token"' in body
    assert "style.css" in body
    assert "main.js" in body
    assert response.headers.get("X-Content-Type-Options") == "nosniff"
    assert response.headers.get("X-Frame-Options") == "DENY"


def test_health_endpoint_reports_ok(client: FlaskClient) -> None:
    """Health check confirms app and SQLite database connectivity."""
    response = client.get("/health")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload == {
        "status": "ok",
        "database": "ok",
        "environment": "testing",
        "rules_version": "FY2025-26-FA2025-v1.0",
        "ollama_configured": True,
    }


def test_static_css_and_js_accessible(client: FlaskClient) -> None:
    """Core static stylesheet and JavaScript files serve cleanly with proper MIME types."""
    css_response = client.get("/static/css/style.css")
    assert css_response.status_code == 200
    assert "text/css" in css_response.content_type
    assert ":root" in css_response.get_data(as_text=True)

    js_response = client.get("/static/js/main.js")
    assert js_response.status_code == 200
    assert "javascript" in js_response.content_type
    assert "AppFoundation" in js_response.get_data(as_text=True)


def test_404_error_handler_renders_custom_template(client: FlaskClient) -> None:
    """Unknown routes return 404 with custom error page and no stack trace."""
    response = client.get("/this-route-does-not-exist")
    assert response.status_code == 404
    body = response.get_data(as_text=True)
    assert "Page Not Found" in body
    assert "Traceback" not in body


def test_500_error_handler_hides_internal_details(app: Flask) -> None:
    """Internal server errors return generic 500 template without leaking exception info."""
    @app.route("/_test_boom")
    def _boom() -> str:
        raise RuntimeError("sensitive internal secret detail")

    app.config["PROPAGATE_EXCEPTIONS"] = False
    test_client = app.test_client()
    response = test_client.get("/_test_boom")
    assert response.status_code == 500
    body = response.get_data(as_text=True)
    assert "Something Went Wrong" in body
    assert "sensitive internal secret detail" not in body
    assert "Traceback" not in body
