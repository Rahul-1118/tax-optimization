"""Comprehensive Phase 7 pytest suite for Tax Analytics & PDF Report Generation."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from pathlib import Path

from flask import Flask
from flask.testing import FlaskClient

from app.extensions import db
from app.models.deduction import Deduction
from app.models.income import OtherIncome, SalaryIncome
from app.models.report import GeneratedReport
from app.services.auth_service import register_user
from app.services.pdf_report_service import resolve_safe_report_path

_META_CSRF_RE = re.compile(r'name="csrf-token"\s+content="([^"]+)"')


def _extract_csrf(client: FlaskClient, url: str = "/reports/") -> str:
    resp = client.get(url)
    match = _META_CSRF_RE.search(resp.get_data(as_text=True))
    assert match is not None
    return match.group(1)


def _register_and_login(
    app: Flask,
    client: FlaskClient,
    email: str = "rep@example.com",
    password: str = "RepPass@123",
    full_name: str = "Kavya Rao",
) -> int:
    with app.app_context():
        user = register_user(full_name=full_name, email=email, password=password)
        user.date_of_birth = date(1993, 3, 10)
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


def test_path_traversal_blocked(app: Flask) -> None:
    with app.app_context():
        assert resolve_safe_report_path("../tax_planner.db") is None
        assert resolve_safe_report_path("..\\secret.pdf") is None
        assert resolve_safe_report_path("sub/report.pdf") is None
        assert resolve_safe_report_path("not_a_pdf.txt") is None
        valid = resolve_safe_report_path("abc123.pdf")
        assert valid is not None and valid.name == "abc123.pdf"


def test_analytics_empty_state_and_auth_required(app: Flask, client: FlaskClient) -> None:
    for path in ("/reports/", "/reports/history", "/reports/api/analytics"):
        assert client.get(path, follow_redirects=False).status_code == 302

    _register_and_login(app, client)
    page = client.get("/reports/")
    assert page.status_code == 200
    assert "No financial records entered" in page.get_data(as_text=True)

    api = client.get("/reports/api/analytics?fy=2025-26")
    assert api.status_code == 200
    payload = api.get_json()
    assert payload["has_income_records"] is False
    assert payload["income_analytics"]["has_trend"] is False


def test_analytics_aggregation_trend_and_pdf_lifecycle(app: Flask, client: FlaskClient) -> None:
    user_id = _register_and_login(app, client)

    with app.app_context():
        # FY 2024-25 + FY 2025-26 records so historical trend triggers
        db.session.add(
            SalaryIncome(
                user_id=user_id,
                financial_year="2024-25",
                employer_name="OldCo",
                basic_salary=Decimal("900000.00"),
            )
        )
        db.session.add(
            SalaryIncome(
                user_id=user_id,
                financial_year="2025-26",
                employer_name="NewCo",
                basic_salary=Decimal("1200000.00"),
                hra=Decimal("300000.00"),
            )
        )
        db.session.add(
            OtherIncome(
                user_id=user_id,
                financial_year="2025-26",
                category="fd_interest",
                source_name="Bank FD",
                amount=Decimal("50000.00"),
            )
        )
        db.session.add(
            Deduction(
                user_id=user_id,
                financial_year="2025-26",
                assessment_year="2026-27",
                section="80C",
                deduction_category="ppf",
                amount_paid=Decimal("180000.00"),
                eligible_amount=Decimal("150000.00"),
            )
        )
        db.session.commit()

    # Check all analytics JSON endpoints
    api_data = client.get("/reports/api/analytics?fy=2025-26").get_json()
    assert api_data["has_income_records"] is True
    assert api_data["income_analytics"]["has_trend"] is True
    assert len(api_data["income_analytics"]["trend"]) == 2
    assert Decimal(api_data["summary_cards"]["total_eligible_deductions_old"]) == Decimal("150000.00")
    assert Decimal(api_data["summary_cards"]["total_eligible_deductions_new"]) == Decimal("0.00")

    assert client.get("/reports/api/income?fy=2025-26").status_code == 200
    assert client.get("/reports/api/deductions?fy=2025-26").status_code == 200
    assert client.get("/reports/api/comparison?fy=2025-26").status_code == 200
    assert client.get("/reports/api/insights?fy=2025-26").status_code == 200

    # Generate downloadable PDF
    tok = _extract_csrf(client, "/reports/history")
    gen = client.post(
        "/reports/generate",
        data={"csrf_token": tok, "fy": "2025-26", "title": "My FY2526 Tax Report"},
        follow_redirects=False,
    )
    assert gen.status_code == 302

    with app.app_context():
        report = GeneratedReport.query.filter_by(user_id=user_id).first()
        assert report is not None
        assert report.file_size_bytes > 1000
        report_id = report.id
        pdf_path = resolve_safe_report_path(report.storage_key)
        assert pdf_path is not None and pdf_path.exists()

    # Download PDF and validate magic bytes & header
    dl = client.get(f"/reports/{report_id}/download")
    assert dl.status_code == 200
    assert dl.mimetype == "application/pdf"
    assert dl.data.startswith(b"%PDF-")
    dl.close()

    # Cross-user download & delete blocked
    other_client = app.test_client()
    _register_and_login(app, other_client, email="intruder@example.com")
    tok_other = _extract_csrf(other_client, "/reports/history")
    assert other_client.get(f"/reports/{report_id}/download").status_code == 403
    assert other_client.post(f"/reports/{report_id}/delete", data={"csrf_token": tok_other}).status_code == 403

    # Owner deletes report -> file removed, source records preserved
    del_resp = client.post(f"/reports/{report_id}/delete", data={"csrf_token": tok})
    assert del_resp.status_code == 302
    assert not pdf_path.exists()
    with app.app_context():
        assert GeneratedReport.query.count() == 0
        assert SalaryIncome.query.filter_by(user_id=user_id).count() == 2
        assert Deduction.query.filter_by(user_id=user_id).count() == 1
        assert client.get(f"/reports/{report_id}/download").status_code == 404
