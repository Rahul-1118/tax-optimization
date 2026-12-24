"""Phase 9 integrated frontend & workspace workflow tests."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from flask import Flask
from flask.testing import FlaskClient

from app.extensions import db
from app.models.deduction import Deduction
from app.models.income import SalaryIncome
from app.services.auth_service import register_user

_META_CSRF_RE = re.compile(r'name="csrf-token"\s+content="([^"]+)"')


def _extract_csrf(client: FlaskClient, url: str = "/dashboard") -> str:
    resp = client.get(url)
    match = _META_CSRF_RE.search(resp.get_data(as_text=True))
    assert match is not None
    return match.group(1)


def _register_and_login(
    app: Flask,
    client: FlaskClient,
    email: str = "p9@example.com",
    password: str = "P9Pass@123",
) -> int:
    with app.app_context():
        user = register_user(full_name="Meera Patel", email=email, password=password)
        user.date_of_birth = date(1991, 4, 15)
        db.session.commit()
        user_id = user.id

    tok = _extract_csrf(client, "/auth/login")
    r = client.post(
        "/auth/login",
        data={"csrf_token": tok, "email": email, "password": password},
        follow_redirects=False,
    )
    assert r.status_code == 302
    return user_id


def test_workspace_routes_require_login(client: FlaskClient) -> None:
    for path in (
        "/dashboard",
        "/tax/simulator",
        "/tax/future-planning",
        "/documents/scanner",
        "/resources/reference",
        "/resources/calendar",
        "/settings/",
    ):
        resp = client.get(path, follow_redirects=False)
        assert resp.status_code == 302
        assert "/auth/login" in resp.headers["Location"]


def test_all_seven_sidebar_groups_and_pages_render(app: Flask, client: FlaskClient) -> None:
    user_id = _register_and_login(app, client)

    with app.app_context():
        db.session.add(
            SalaryIncome(
                user_id=user_id,
                financial_year="2025-26",
                employer_name="Vertex Ltd",
                basic_salary=Decimal("1275000.00"),
            )
        )
        db.session.commit()

    # Dashboard renders all 7 navigation groups + real readiness score
    dash = client.get("/dashboard")
    assert dash.status_code == 200
    body = dash.get_data(as_text=True)
    for group_label in (
        "Overview",
        "Tax Profile",
        "Planning Lab",
        "AI Assistant",
        "Resources",
        "Reports",
        "Settings",
    ):
        assert group_label in body
    assert "65%" in body  # DOB(20) + ResStatus(15) + Income(30)

    # Document scanner honestly discloses OCR backend pending
    scanner = client.get("/documents/scanner")
    assert scanner.status_code == 200
    assert "OCR" in scanner.get_data(as_text=True)
    assert "not yet implemented" in scanner.get_data(as_text=True).lower()

    # Reference Centre search works against official curated snippets
    ref = client.get("/resources/reference?q=80C")
    assert ref.status_code == 200
    assert "1,50,000" in ref.get_data(as_text=True)

    # Tax Calendar renders FY 2025-26 compliance dates
    cal = client.get("/resources/calendar")
    assert cal.status_code == 200
    assert "31 Jul 2026" in cal.get_data(as_text=True)

    # Settings renders cleanly
    settings = client.get("/settings/")
    assert settings.status_code == 200
    assert "In-App Reminders Only" in settings.get_data(as_text=True)


def test_what_if_simulator_non_mutating_and_future_planning(app: Flask, client: FlaskClient) -> None:
    user_id = _register_and_login(app, client)

    with app.app_context():
        db.session.add(
            SalaryIncome(
                user_id=user_id,
                financial_year="2025-26",
                employer_name="SimCorp",
                basic_salary=Decimal("1500000.00"),
            )
        )
        db.session.commit()

    sim_page = client.get("/tax/simulator")
    assert sim_page.status_code == 200

    tok = _extract_csrf(client, "/tax/simulator")
    sim_resp = client.post(
        "/tax/api/simulate",
        json={
            "financial_year": "2025-26",
            "delta_salary": "100000",
            "extra_80c": "150000",
            "extra_80d": "25000",
        },
        headers={"X-CSRFToken": tok},
    )
    assert sim_resp.status_code == 200
    data = sim_resp.get_json()
    assert data["ok"] is True
    assert data["temporary"] is True
    assert Decimal(data["new_taxable_income"]) == Decimal("1525000")

    # Verify NO database records were mutated or added
    with app.app_context():
        sal = SalaryIncome.query.filter_by(user_id=user_id).first()
        assert sal is not None and sal.basic_salary == Decimal("1500000.00")
        assert Deduction.query.filter_by(user_id=user_id).count() == 0

    # Future planning projection works cleanly
    fp_resp = client.post(
        "/tax/future-planning",
        data={
            "csrf_token": tok,
            "expected_salary": "2000000",
            "expected_other": "50000",
            "expected_80c": "150000",
            "expected_80d": "25000",
            "expected_80ccd_2": "0",
        },
    )
    assert fp_resp.status_code == 200
    assert "Projected New Regime Tax" in fp_resp.get_data(as_text=True)
