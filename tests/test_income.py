"""Comprehensive Phase 3 pytest suite for Income Management and isolation."""

from __future__ import annotations

import re
from decimal import Decimal

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app.models.income import (
    CapitalGain,
    HousePropertyIncome,
    OtherIncome,
    SalaryIncome,
)
from app.services.auth_service import register_user
from app.utils.financial_year import format_ay_label, format_fy_label, format_inr

_CSRF_RE = re.compile(r'name="csrf_token"[^>]*value="([^"]+)"')
_META_CSRF_RE = re.compile(r'name="csrf-token"\s+content="([^"]+)"')


def _extract_csrf(client: FlaskClient, url: str) -> str:
    resp = client.get(url)
    body = resp.get_data(as_text=True)
    match = _CSRF_RE.search(body) or _META_CSRF_RE.search(body)
    assert match is not None, f"CSRF token missing on {url}"
    return match.group(1)


def _register_and_login(
    app: Flask,
    client: FlaskClient,
    email: str = "taxpayer@example.com",
    password: str = "TaxPass@123",
    full_name: str = "Ananya Verma",
) -> int:
    with app.app_context():
        user = register_user(full_name=full_name, email=email, password=password)
        user_id = user.id

    token = _extract_csrf(client, "/auth/login")
    resp = client.post(
        "/auth/login",
        data={"csrf_token": token, "email": email, "password": password},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    return user_id


# ---------------------------------------------------------------------------
# Financial Year & INR formatting unit checks
# ---------------------------------------------------------------------------


def test_financial_year_and_inr_helpers() -> None:
    assert format_fy_label("2025-26") == "FY 2025–26"
    assert format_ay_label("2025-26") == "AY 2026–27"
    assert format_inr(Decimal("1234567.5")) == "₹12,34,567.50"
    assert format_inr(Decimal("0")) == "₹0.00"
    assert format_inr(Decimal("-2500.25")) == "-₹2,500.25"


# ---------------------------------------------------------------------------
# Salary Income CRUD & validation
# ---------------------------------------------------------------------------


def test_salary_income_add_gross_calc_edit_delete(
    app: Flask, client: FlaskClient
) -> None:
    _register_and_login(app, client)
    token = _extract_csrf(client, "/income/salary")

    resp = client.post(
        "/income/salary",
        data={
            "csrf_token": token,
            "financial_year": "2025-26",
            "employer_name": "Innova Systems",
            "salary_frequency": "annual",
            "employment_start_date": "2025-04-01",
            "employment_end_date": "2026-03-31",
            "basic_salary": "600000.00",
            "dearness_allowance": "50000.00",
            "hra": "240000.00",
            "special_allowance": "180000.00",
            "other_allowances": "30000.00",
            "bonus": "100000.00",
            "commission": "0.00",
            "perquisites": "25000.00",
            "other_salary_components": "15000.00",
            "employer_contributions": "72000.00",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 302

    with app.app_context():
        record = SalaryIncome.query.first()
        assert record is not None
        assert record.gross_salary == Decimal("1240000.00")
        # Employer contribution NOT double-counted inside gross_salary
        assert record.employer_contributions == Decimal("72000.00")
        assert record.total_with_employer_contributions == Decimal("1312000.00")
        record_id = record.id

    # Edit record (browser submits every field; zeroed fields explicitly cleared)
    edit_token = _extract_csrf(client, f"/income/records/salary/{record_id}/edit")
    edit_resp = client.post(
        f"/income/records/salary/{record_id}/edit",
        data={
            "csrf_token": edit_token,
            "financial_year": "2025-26",
            "employer_name": "Innova Systems Pvt Ltd",
            "salary_frequency": "annual",
            "basic_salary": "650000.00",
            "dearness_allowance": "0.00",
            "hra": "240000.00",
            "special_allowance": "0.00",
            "other_allowances": "0.00",
            "bonus": "0.00",
            "commission": "0.00",
            "perquisites": "0.00",
            "other_salary_components": "0.00",
            "employer_contributions": "78000.00",
        },
        follow_redirects=True,
    )
    assert edit_resp.status_code == 200
    assert "Innova Systems Pvt Ltd" in edit_resp.get_data(as_text=True)

    with app.app_context():
        from app.extensions import db as _db
        updated = _db.session.get(SalaryIncome, record_id)
        assert updated is not None
        assert updated.gross_salary == Decimal("890000.00")

    # Delete record
    del_token = _extract_csrf(client, f"/income/records/salary/{record_id}")
    del_resp = client.post(
        f"/income/records/salary/{record_id}/delete",
        data={"csrf_token": del_token},
        follow_redirects=False,
    )
    assert del_resp.status_code == 302
    with app.app_context():
        assert SalaryIncome.query.count() == 0


def test_salary_income_rejects_negative_and_invalid_dates(
    app: Flask, client: FlaskClient
) -> None:
    _register_and_login(app, client)
    token = _extract_csrf(client, "/income/salary")

    resp = client.post(
        "/income/salary",
        data={
            "csrf_token": token,
            "financial_year": "2025-26",
            "salary_frequency": "annual",
            "employment_start_date": "2026-03-01",
            "employment_end_date": "2025-04-01",
            "basic_salary": "-5000.00",
        },
    )
    assert resp.status_code == 400
    body = resp.get_data(as_text=True).lower()
    assert "cannot be negative" in body
    assert "end date" in body
    with app.app_context():
        assert SalaryIncome.query.count() == 0


# ---------------------------------------------------------------------------
# Other Income CRUD & validation
# ---------------------------------------------------------------------------


def test_other_income_multiple_sources_edit_delete_and_validation(
    app: Flask, client: FlaskClient
) -> None:
    _register_and_login(app, client)
    token = _extract_csrf(client, "/income/other")

    for category, source, amount in [
        ("savings_interest", "SBI Savings", "12450.50"),
        ("dividend", "TCS Dividend", "18000.00"),
        ("freelance_professional", "Design Consulting", "150000.00"),
    ]:
        r = client.post(
            "/income/other",
            data={
                "csrf_token": token,
                "financial_year": "2025-26",
                "category": category,
                "source_name": source,
                "amount": amount,
            },
            follow_redirects=False,
        )
        assert r.status_code == 302

    with app.app_context():
        assert OtherIncome.query.count() == 3
        first_id = OtherIncome.query.filter_by(category="savings_interest").first().id

    # Invalid category rejected
    bad_cat = client.post(
        "/income/other",
        data={
            "csrf_token": token,
            "financial_year": "2025-26",
            "category": "not_a_real_category",
            "source_name": "Bad Entry",
            "amount": "100.00",
        },
    )
    assert bad_cat.status_code == 400

    # Negative amount rejected
    neg_amt = client.post(
        "/income/other",
        data={
            "csrf_token": token,
            "financial_year": "2025-26",
            "category": "other",
            "source_name": "Negative Test",
            "amount": "-10.00",
        },
    )
    assert neg_amt.status_code == 400

    # Edit & delete first record
    edit_resp = client.post(
        f"/income/records/other/{first_id}/edit",
        data={
            "csrf_token": token,
            "financial_year": "2025-26",
            "category": "savings_interest",
            "source_name": "SBI Savings Updated",
            "amount": "14000.00",
        },
        follow_redirects=True,
    )
    assert edit_resp.status_code == 200
    assert "SBI Savings Updated" in edit_resp.get_data(as_text=True)

    del_resp = client.post(
        f"/income/records/other/{first_id}/delete",
        data={"csrf_token": token},
        follow_redirects=False,
    )
    assert del_resp.status_code == 302
    with app.app_context():
        assert OtherIncome.query.count() == 2


# ---------------------------------------------------------------------------
# House Property CRUD & validation
# ---------------------------------------------------------------------------


def test_house_property_multiple_usages_and_validation(
    app: Flask, client: FlaskClient
) -> None:
    _register_and_login(app, client)
    token = _extract_csrf(client, "/income/house-property")

    # Self-occupied
    r1 = client.post(
        "/income/house-property",
        data={
            "csrf_token": token,
            "financial_year": "2025-26",
            "property_description": "Primary Residence",
            "property_type": "residential",
            "property_usage": "self_occupied",
            "ownership_share": "100.00",
            "gross_annual_rent": "0.00",
            "municipal_taxes_paid": "12000.00",
            "home_loan_interest": "180000.00",
        },
        follow_redirects=False,
    )
    assert r1.status_code == 302

    # Let-out joint property (50% share)
    r2 = client.post(
        "/income/house-property",
        data={
            "csrf_token": token,
            "financial_year": "2025-26",
            "property_description": "Rental Apartment",
            "property_type": "residential",
            "property_usage": "let_out",
            "ownership_share": "50.00",
            "gross_annual_rent": "360000.00",
            "municipal_taxes_paid": "8000.00",
            "home_loan_interest": "90000.00",
        },
        follow_redirects=False,
    )
    assert r2.status_code == 302

    with app.app_context():
        assert HousePropertyIncome.query.count() == 2
        let_out = HousePropertyIncome.query.filter_by(property_usage="let_out").first()
        assert let_out is not None
        assert let_out.gross_rent_share == Decimal("180000.00")

    # Ownership share > 100% rejected
    bad_share = client.post(
        "/income/house-property",
        data={
            "csrf_token": token,
            "financial_year": "2025-26",
            "property_description": "Invalid Share Property",
            "property_type": "residential",
            "property_usage": "let_out",
            "ownership_share": "150.00",
            "gross_annual_rent": "100000.00",
        },
    )
    assert bad_share.status_code == 400
    assert "at most 100%" in bad_share.get_data(as_text=True)

    # Negative rent rejected
    bad_rent = client.post(
        "/income/house-property",
        data={
            "csrf_token": token,
            "financial_year": "2025-26",
            "property_description": "Negative Rent Property",
            "property_type": "commercial",
            "property_usage": "let_out",
            "ownership_share": "100.00",
            "gross_annual_rent": "-500.00",
        },
    )
    assert bad_rent.status_code == 400


# ---------------------------------------------------------------------------
# Capital Gains CRUD & validation
# ---------------------------------------------------------------------------


def test_capital_gains_stcg_ltcg_and_validation(
    app: Flask, client: FlaskClient
) -> None:
    _register_and_login(app, client)
    token = _extract_csrf(client, "/income/capital-gains")

    # STCG Listed Equity
    r1 = client.post(
        "/income/capital-gains",
        data={
            "csrf_token": token,
            "financial_year": "2025-26",
            "gain_type": "stcg",
            "asset_category": "listed_equity",
            "asset_description": "HDFC Bank Shares",
            "purchase_date": "2025-05-01",
            "sale_date": "2025-11-01",
            "purchase_value": "100000.00",
            "sale_value": "135000.00",
            "eligible_expenses": "1000.00",
        },
        follow_redirects=False,
    )
    assert r1.status_code == 302

    # LTCG Equity Mutual Fund
    r2 = client.post(
        "/income/capital-gains",
        data={
            "csrf_token": token,
            "financial_year": "2025-26",
            "gain_type": "ltcg",
            "asset_category": "equity_mf",
            "asset_description": "Nifty 50 Index Fund",
            "purchase_date": "2022-01-15",
            "sale_date": "2025-08-15",
            "purchase_value": "200000.00",
            "sale_value": "340000.00",
            "eligible_expenses": "0.00",
        },
        follow_redirects=False,
    )
    assert r2.status_code == 302

    with app.app_context():
        assert CapitalGain.query.count() == 2
        stcg = CapitalGain.query.filter_by(gain_type="stcg").first()
        assert stcg is not None
        assert stcg.raw_gain_loss == Decimal("34000.00")

    # Sale date before purchase date rejected
    bad_dates = client.post(
        "/income/capital-gains",
        data={
            "csrf_token": token,
            "financial_year": "2025-26",
            "gain_type": "stcg",
            "asset_category": "gold",
            "asset_description": "Gold ETF",
            "purchase_date": "2025-10-10",
            "sale_date": "2025-09-01",
            "purchase_value": "50000.00",
            "sale_value": "60000.00",
        },
    )
    assert bad_dates.status_code == 400
    assert "sale date cannot be earlier" in bad_dates.get_data(as_text=True).lower()

    # Negative purchase value rejected
    bad_money = client.post(
        "/income/capital-gains",
        data={
            "csrf_token": token,
            "financial_year": "2025-26",
            "gain_type": "ltcg",
            "asset_category": "property",
            "asset_description": "Plot",
            "purchase_date": "2020-01-01",
            "sale_date": "2025-06-01",
            "purchase_value": "-1000.00",
            "sale_value": "500000.00",
        },
    )
    assert bad_money.status_code == 400


# ---------------------------------------------------------------------------
# Security, isolation & CSRF tests
# ---------------------------------------------------------------------------


def test_unauthenticated_income_routes_redirect_to_login(client: FlaskClient) -> None:
    for path in (
        "/income/",
        "/income/salary",
        "/income/other",
        "/income/house-property",
        "/income/capital-gains",
    ):
        resp = client.get(path, follow_redirects=False)
        assert resp.status_code == 302
        assert "/auth/login" in resp.headers["Location"]


def test_cross_user_income_record_isolation(app: Flask) -> None:
    client_a = app.test_client()
    client_b = app.test_client()

    _register_and_login(app, client_a, email="user.a@example.com", full_name="User A")
    _register_and_login(app, client_b, email="user.b@example.com", full_name="User B")

    token_b = _extract_csrf(client_b, "/income/other")
    r = client_b.post(
        "/income/other",
        data={
            "csrf_token": token_b,
            "financial_year": "2025-26",
            "category": "dividend",
            "source_name": "Private B Dividend",
            "amount": "95000.00",
        },
        follow_redirects=False,
    )
    assert r.status_code == 302

    with app.app_context():
        rec_b = OtherIncome.query.filter_by(source_name="Private B Dividend").first()
        assert rec_b is not None
        rec_b_id = rec_b.id

    # User A cannot view, edit, or delete User B's record
    assert client_a.get(f"/income/records/other/{rec_b_id}").status_code == 403
    assert client_a.get(f"/income/records/other/{rec_b_id}/edit").status_code == 403

    token_a = _extract_csrf(client_a, "/income/")
    assert (
        client_a.post(
            f"/income/records/other/{rec_b_id}/edit",
            data={
                "csrf_token": token_a,
                "financial_year": "2025-26",
                "category": "dividend",
                "source_name": "Tampered",
                "amount": "1.00",
            },
        ).status_code
        == 403
    )
    assert (
        client_a.post(
            f"/income/records/other/{rec_b_id}/delete",
            data={"csrf_token": token_a},
        ).status_code
        == 403
    )

    with app.app_context():
        assert OtherIncome.query.filter_by(source_name="Private B Dividend").count() == 1


def test_income_csrf_protection_enforced(app: Flask, client: FlaskClient) -> None:
    _register_and_login(app, client)
    resp = client.post(
        "/income/other",
        data={
            "financial_year": "2025-26",
            "category": "other",
            "source_name": "No CSRF",
            "amount": "500.00",
        },
    )
    assert resp.status_code == 400


# ---------------------------------------------------------------------------
# Income Overview dashboard tests
# ---------------------------------------------------------------------------


def test_income_overview_empty_state_and_fy_filtering(
    app: Flask, client: FlaskClient
) -> None:
    _register_and_login(app, client)

    empty_resp = client.get("/income/?fy=2025-26")
    assert empty_resp.status_code == 200
    body = empty_resp.get_data(as_text=True)
    assert "No income recorded" in body
    assert "NOT final taxable income" in body

    # Add salary for FY 2025-26 and other income for FY 2024-25
    token = _extract_csrf(client, "/income/salary")
    client.post(
        "/income/salary",
        data={
            "csrf_token": token,
            "financial_year": "2025-26",
            "employer_name": "FY2526 Corp",
            "salary_frequency": "annual",
            "basic_salary": "500000.00",
            "hra": "100000.00",
        },
    )
    client.post(
        "/income/other",
        data={
            "csrf_token": token,
            "financial_year": "2024-25",
            "category": "fd_interest",
            "source_name": "Prior Year FD",
            "amount": "25000.00",
        },
    )

    fy_25_26 = client.get("/income/?fy=2025-26").get_data(as_text=True)
    assert "FY2526 Corp" in fy_25_26
    assert "₹6,00,000.00" in fy_25_26
    assert "Prior Year FD" not in fy_25_26

    fy_24_25 = client.get("/income/?fy=2024-25").get_data(as_text=True)
    assert "Prior Year FD" in fy_24_25
    assert "₹25,000.00" in fy_24_25
    assert "FY2526 Corp" not in fy_24_25
