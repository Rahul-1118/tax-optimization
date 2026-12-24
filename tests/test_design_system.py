"""Phase 8 Design System asset, token, and dev-only showcase tests."""

from __future__ import annotations

from flask import Flask
from flask.testing import FlaskClient


def test_modular_css_files_and_brand_tokens_served(client: FlaskClient) -> None:
    css_files = (
        "design-tokens.css",
        "themes.css",
        "typography.css",
        "base.css",
        "layout.css",
        "components.css",
        "utilities.css",
        "style.css",
    )
    for name in css_files:
        resp = client.get(f"/static/css/{name}")
        assert resp.status_code == 200, f"{name} missing"
        assert "text/css" in resp.content_type

    tokens = client.get("/static/css/design-tokens.css").get_data(as_text=True).lower()
    assert "#141619" in tokens
    assert "#1d4ed8" in tokens
    assert "#f7f4ee" in tokens
    assert "#b45309" in tokens

    dark_theme = client.get("/static/css/themes.css").get_data(as_text=True)
    assert 'data-theme="dark"' in dark_theme


def test_brand_logo_svg_accessible(client: FlaskClient) -> None:
    resp = client.get("/static/images/logo-mark.svg")
    assert resp.status_code == 200
    assert "svg" in resp.content_type
    assert "#141619" in resp.get_data(as_text=True)


def test_design_system_showcase_dev_only(app: Flask, client: FlaskClient) -> None:
    # Allowed in testing/debug mode
    resp = client.get("/design-system")
    assert resp.status_code == 200
    assert "FinTech Design System Showcase" in resp.get_data(as_text=True)

    # Blocked (404) when neither debug nor testing
    app.config["TESTING"] = False
    app.config["DEBUG"] = False
    prod_like = app.test_client()
    assert prod_like.get("/design-system").status_code == 404
    app.config["TESTING"] = True
