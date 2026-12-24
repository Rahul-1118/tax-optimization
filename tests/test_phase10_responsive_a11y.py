"""Phase 10 responsive CSS, mobile drawer, and WCAG 2.2 AA baseline checks."""

from __future__ import annotations

import re
from datetime import date

from flask import Flask
from flask.testing import FlaskClient

from app.extensions import db
from app.services.auth_service import register_user

_META_CSRF_RE = re.compile(r'name="csrf-token"\s+content="([^"]+)"')


def _login(app: Flask, client: FlaskClient) -> None:
    with app.app_context():
        user = register_user(full_name="A11y User", email="a11y@example.com", password="A11yPass@123")
        user.date_of_birth = date(1990, 1, 1)
        db.session.commit()
    html = client.get("/auth/login").get_data(as_text=True)
    tok = _META_CSRF_RE.search(html).group(1)
    client.post(
        "/auth/login",
        data={"csrf_token": tok, "email": "a11y@example.com", "password": "A11yPass@123"},
    )


def test_responsive_css_breakpoints_and_wcag_rules(client: FlaskClient) -> None:
    resp = client.get("/static/css/responsive.css")
    assert resp.status_code == 200
    css = resp.get_data(as_text=True)
    for bp in ("480px", "767px", "1023px", "1279px", "1280px"):
        assert bp in css
    assert "clamp(" in css
    assert "2.75rem" in css  # 44px mobile touch targets
    assert "prefers-reduced-motion" in css
    assert "has-drawer-open" in css
    assert "focus-visible" in css

    style_css = client.get("/static/css/style.css").get_data(as_text=True)
    assert "responsive.css" in style_css


def test_landmarks_skip_link_drawer_and_aria_attributes(app: Flask, client: FlaskClient) -> None:
    _login(app, client)
    for path in (
        "/dashboard",
        "/income/",
        "/deductions/",
        "/tax/",
        "/tax/simulator",
        "/assistant/",
        "/reports/",
        "/resources/reference",
        "/resources/calendar",
        "/settings/",
    ):
        resp = client.get(path)
        assert resp.status_code == 200
        body = resp.get_data(as_text=True)
        assert 'lang="en"' in body
        assert "skip-link" in body
        assert 'id="main-content"' in body
        assert 'data-sidebar-backdrop' in body
        assert 'data-sidebar-close' in body
        assert 'aria-label="Close navigation menu"' in body
        assert 'aria-label="Toggle light and dark theme"' in body
        assert "<title>" in body
        assert 'role="banner"' in body
        assert 'role="contentinfo"' in body
