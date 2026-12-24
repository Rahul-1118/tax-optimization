"""Comprehensive Phase 5 pytest suite for Deduction Management & Optimisation."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from flask import Flask
from flask.testing import FlaskClient

from app.extensions import db
from app.models.deduction import Deduction
from app.models.income import SalaryIncome
from app.models.tax import TaxCalculation
from app.services.auth_service import register_user
from app.services.eligibility_service import (
    aggregate_deductions,
    compute_hra_exemption,
    compute_single_entry_eligibility,
)

_CSRF_RE = re.compile(r'name="csrf_token"[^>]*value="([^"]+)"')
_META_CSRF_RE = re.compile(r'name="csrf-token"\s+content="([^"]+)"')


def _extract_csrf(client: FlaskClient, url: str) -> str:
    resp = client.get(url)
    body = resp.get_data(as_text=True)
    match = _CSRF_RE.search(body) or _META_CSRF_RE.search(body)
    assert match is not None
    return match.group(1)


def _register_and_login(
    app: Flask,
    client: FlaskClient,
    email: str = "ded@example.com",
    password: str = "DedPass@123",
    dob: date = date(1992, 5, 1),
) -> int:
    with app.app_context():
        user = register_user(full_name="Ded User", email=email, password=password)
        user.date_of_birth = dob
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


def _make_ded(section: str, category: str, amount: str, meta: dict | None = None) -> Deduction:
    d = Deduction(
        user_id=1,
        financial_year="2025-26",
        assessment_year="2026-27",
        section=section,
        deduction_category=category,
        amount_paid=Decimal(amount),
        eligible_amount=Decimal("0.00"),
    )
    if meta:
        d.set_metadata(meta)
    return d


# ---------------------------------------------------------------------------
# Eligibility unit tests (80C, 80D, 80CCD, 80E, 80G, 80TTA/TTB, 80U/DD, 24b, HRA)
# ---------------------------------------------------------------------------


def test_80cce_combined_limit_and_no_80ccd1b_double_count() -> None:
    records = [
        _make_ded("80C", "ppf", "100000"),
        _make_ded("80C", "elss", "80000"),
        _make_ded("80CCD_1", "nps_employee", "20000"),
        _make_ded("80CCD_1B", "nps_additional", "60000"),
    ]
    agg = aggregate_deductions(
        records,
        date_of_birth=date(1990, 1, 1),
        residential_status="resident",
        employment_type="salaried",
    )
    assert agg.sec_80cce_claimed == Decimal("200000.00")
    assert agg.sec_80cce_eligible == Decimal("150000.00")
    assert agg.sec_80cce_remaining == Decimal("0.00")
    assert agg.old_inputs.sec_80ccd_1b == Decimal("50000.00")
    assert agg.new_inputs.sec_80c == Decimal("0.00")
    assert agg.new_inputs.sec_80ccd_1b == Decimal("0.00")


def test_80ccd2_private_old_10_vs_new_14_percent() -> None:
    records = [
        _make_ded("80CCD_2", "nps_employer", "150000", {"employer_sector": "private"}),
    ]
    agg = aggregate_deductions(
        records,
        date_of_birth=date(1990, 1, 1),
        residential_status="resident",
        employment_type="salaried",
        salary_basic_da=Decimal("1000000"),
    )
    # Private sector: 10% under Old = ₹1,00,000; 14% under New = ₹1,40,000
    assert agg.old_inputs.sec_80ccd_2 == Decimal("100000.00")
    assert agg.new_inputs.sec_80ccd_2 == Decimal("140000.00")


def test_80d_age_caps_and_preventive_sublimit() -> None:
    records = [
        _make_ded("80D", "self_family_insurance", "23000", {"insured_age_group": "below_60"}),
        _make_ded("80D", "parents_insurance", "48000", {"insured_age_group": "senior"}),
        _make_ded("80D", "preventive_checkup", "7000"),  # capped at ₹5,000 sub-limit
    ]
    agg = aggregate_deductions(
        records,
        date_of_birth=date(1990, 1, 1),
        residential_status="resident",
        employment_type="salaried",
    )
    # Self cap 25k: 23k + 2k preventive = 25k; remaining 2k (within 5k cap)? Wait:
    # Preventive capped at 5k -> 23k + 5k = 28k -> 25k self + 3k spillover? Actually
    # min(48k + 3k, 50k) = 50k -> total 75k!
    assert agg.sec_80d_self_limit == Decimal("25000.00")
    assert agg.sec_80d_parents_limit == Decimal("50000.00")
    assert agg.sec_80d_preventive_eligible == Decimal("5000.00")
    assert agg.sec_80d_total_eligible == Decimal("75000.00")


def test_other_deductions_80e_80g_80tta_80ttb_80u_80dd_24b() -> None:
    # 80E valid within 8 years
    elig_80e, _ = compute_single_entry_eligibility(
        section="80E",
        category="education_loan",
        amount_paid=Decimal("45000"),
        metadata={"loan_start_date": "2022-04-01"},
    )
    assert elig_80e == Decimal("45000.00")

    # 80E expired (>8 yrs)
    elig_80e_old, warns = compute_single_entry_eligibility(
        section="80E",
        category="education_loan",
        amount_paid=Decimal("45000"),
        metadata={"loan_start_date": "2015-04-01"},
    )
    assert elig_80e_old == Decimal("0.00")
    assert warns

    # 80G cash > ₹2,000 disallowed
    elig_80g_cash, _ = compute_single_entry_eligibility(
        section="80G",
        category="donation_100_no_limit",
        amount_paid=Decimal("5000"),
        metadata={"payment_mode": "cash"},
    )
    assert elig_80g_cash == Decimal("0.00")

    # 80G 50% digital
    elig_80g_50, _ = compute_single_entry_eligibility(
        section="80G",
        category="donation_50_no_limit",
        amount_paid=Decimal("10000"),
        metadata={"payment_mode": "non_cash"},
    )
    assert elig_80g_50 == Decimal("5000.00")

    # 80TTA vs 80TTB senior exclusivity
    agg_senior = aggregate_deductions(
        [
            _make_ded("80TTA", "savings_interest", "10000"),
            _make_ded("80TTB", "senior_interest", "60000"),
        ],
        date_of_birth=date(1960, 1, 1),
        residential_status="resident",
        employment_type="salaried",
    )
    assert agg_senior.old_inputs.sec_80tta_80ttb == Decimal("50000.00")

    # 80U & 80DD require confirmation
    elig_80u_unconf, _ = compute_single_entry_eligibility(
        section="80U",
        category="self_disability",
        amount_paid=Decimal("75000"),
        metadata={"disability_certified": False},
    )
    assert elig_80u_unconf == Decimal("0.00")

    elig_80dd_sev, _ = compute_single_entry_eligibility(
        section="80DD",
        category="dependent_severe_disability",
        amount_paid=Decimal("125000"),
        metadata={"disability_certified": True},
    )
    assert elig_80dd_sev == Decimal("125000.00")

    # 24(b) kept reference-only to avoid double-counting House Property head
    elig_24b, warns_24b = compute_single_entry_eligibility(
        section="24B",
        category="home_loan_interest",
        amount_paid=Decimal("180000"),
        metadata={},
    )
    assert elig_24b == Decimal("0.00")
    assert warns_24b


def test_hra_exemption_metro_and_non_metro() -> None:
    # Basic+DA = 6,00,000 | HRA = 2,40,000 | Rent = 2,00,000
    # Rent - 10% = 2,00,000 - 60,000 = 1,40,000 (lowest!)
    assert (
        compute_hra_exemption(
            basic_plus_da=Decimal("600000"),
            hra_received=Decimal("240000"),
            rent_paid=Decimal("200000"),
            is_metro=True,
        )
        == Decimal("140000.00")
    )
    # High rent: 50% metro (3,00,000) vs 40% non-metro (2,40,000) vs HRA (3,20,000)
    assert (
        compute_hra_exemption(
            basic_plus_da=Decimal("600000"),
            hra_received=Decimal("320000"),
            rent_paid=Decimal("400000"),
            is_metro=False,
        )
        == Decimal("240000.00")
    )


# ---------------------------------------------------------------------------
# Routes, Duplicate Prevention, Integration, Scenarios & Security
# ---------------------------------------------------------------------------


def test_deduction_crud_duplicate_prevention_and_phase4_integration(
    app: Flask, client: FlaskClient
) -> None:
    user_id = _register_and_login(app, client)

    with app.app_context():
        db.session.add(
            SalaryIncome(
                user_id=user_id,
                financial_year="2025-26",
                employer_name="FinCorp",
                basic_salary=Decimal("1000000.00"),
                hra=Decimal("300000.00"),
            )
        )
        db.session.commit()

    # Save baseline tax calculation (no deductions)
    tax_tok = _extract_csrf(client, "/tax/")
    r_tax = client.post("/tax/", data={"csrf_token": tax_tok, "fy": "2025-26", "regime": "both"})
    assert r_tax.status_code == 302
    with app.app_context():
        base_calc = TaxCalculation.query.filter_by(user_id=user_id).first()
        assert base_calc is not None
        base_old_tax = base_calc.old_tax_liability
        base_calc_id = base_calc.id

    # Add ₹1,50,000 PPF under 80C
    ded_tok = _extract_csrf(client, "/deductions/add")
    add_data = {
        "csrf_token": ded_tok,
        "financial_year": "2025-26",
        "section": "80C",
        "deduction_category": "ppf",
        "amount_paid": "150000.00",
        "payment_date": "2025-07-01",
        "description": "PPF Deposit FY2526",
    }
    r_add = client.post("/deductions/add", data=add_data, follow_redirects=False)
    assert r_add.status_code == 302

    # Duplicate rejected with 409
    r_dup = client.post("/deductions/add", data=add_data)
    assert r_dup.status_code == 409
    assert "already been recorded" in r_dup.get_data(as_text=True).lower()

    # Old saved snapshot automatically flagged as Outdated!
    stale_page = client.get(f"/tax/results/{base_calc_id}").get_data(as_text=True)
    assert "Outdated Snapshot" in stale_page

    # Tax Optimisation temporary scenario does NOT modify DB count
    opt_tok = _extract_csrf(client, "/deductions/optimisation")
    opt_resp = client.post(
        "/deductions/optimisation",
        data={
            "csrf_token": opt_tok,
            "extra_80d": "25000.00",
            "extra_80ccd_1b": "50000.00",
        },
    )
    assert opt_resp.status_code == 200
    assert "Temporary Scenario Result" in opt_resp.get_data(as_text=True)
    with app.app_context():
        assert Deduction.query.filter_by(user_id=user_id).count() == 1

    # Re-run tax calc -> Old Regime liability dropped because of 80C deduction
    client.post("/tax/", data={"csrf_token": tax_tok, "fy": "2025-26", "regime": "both"})
    with app.app_context():
        latest_calc = (
            TaxCalculation.query.filter_by(user_id=user_id)
            .order_by(TaxCalculation.id.desc())
            .first()
        )
        assert latest_calc is not None
        assert latest_calc.old_tax_liability < base_old_tax


def test_deduction_routes_auth_and_cross_user_isolation(app: Flask) -> None:
    anon = app.test_client()
    for path in ("/deductions/", "/deductions/add", "/deductions/optimisation"):
        assert anon.get(path, follow_redirects=False).status_code == 302

    client_a = app.test_client()
    client_b = app.test_client()
    _register_and_login(app, client_a, email="d.a@example.com")
    _register_and_login(app, client_b, email="d.b@example.com")

    tok_b = _extract_csrf(client_b, "/deductions/add")
    client_b.post(
        "/deductions/add",
        data={
            "csrf_token": tok_b,
            "financial_year": "2025-26",
            "section": "80C",
            "deduction_category": "elss",
            "amount_paid": "50000.00",
            "description": "User B ELSS",
        },
    )
    with app.app_context():
        rec_b = Deduction.query.filter_by(description="User B ELSS").first()
        assert rec_b is not None
        rec_b_id = rec_b.id

    tok_a = _extract_csrf(client_a, "/deductions/")
    assert client_a.get(f"/deductions/{rec_b_id}").status_code == 403
    assert client_a.get(f"/deductions/{rec_b_id}/edit").status_code == 403
    assert (
        client_a.post(
            f"/deductions/{rec_b_id}/delete",
            data={"csrf_token": tok_a},
        ).status_code
        == 403
    )
