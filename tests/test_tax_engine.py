"""Independent expected-value test suite for the FY 2025–26 Tax Engine (Phase 4).

Every expected value below is computed independently by hand directly from
Finance Act, 2025 / Income-tax Act, 1961 rules — NOT by calling internal
helper functions.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app.extensions import db
from app.models.income import SalaryIncome
from app.models.tax import TaxCalculation
from app.services.auth_service import register_user
from app.services.tax_comparison_service import compare_regimes_from_bundle
from app.services.tax_engine import (
    CapitalGainRecordInput,
    DeductionInputs,
    HousePropertyRecordInput,
    OtherIncomeRecordInput,
    SalaryRecordInput,
    TaxInputBundle,
    TaxpayerProfile,
    UnsupportedFinancialYearError,
    calculate_cess,
    calculate_regime_tax,
    determine_age_category,
    get_tax_rules,
    round_to_nearest_ten,
)

_CSRF_RE = re.compile(r'name="csrf_token"[^>]*value="([^"]+)"')
_META_CSRF_RE = re.compile(r'name="csrf-token"\s+content="([^"]+)"')


def _extract_csrf(client: FlaskClient, url: str) -> str:
    resp = client.get(url)
    body = resp.get_data(as_text=True)
    match = _CSRF_RE.search(body) or _META_CSRF_RE.search(body)
    assert match is not None
    return match.group(1)


def _profile(
    dob: date | None = date(1990, 6, 15),
    residential_status: str = "resident",
    fy: str = "2025-26",
) -> TaxpayerProfile:
    return TaxpayerProfile(
        full_name="Test Taxpayer",
        date_of_birth=dob,
        residential_status=residential_status,
        employment_type="salaried",
        financial_year=fy,
    )


def _register_and_login(
    app: Flask,
    client: FlaskClient,
    email: str = "tax@example.com",
    password: str = "TaxPass@123",
    dob: date | None = date(1990, 6, 15),
) -> int:
    with app.app_context():
        user = register_user(full_name="Tax User", email=email, password=password)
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


# ---------------------------------------------------------------------------
# Rounding & Age Category unit tests
# ---------------------------------------------------------------------------


def test_section_288a_and_288b_rounding() -> None:
    assert round_to_nearest_ten(Decimal("1254.99")) == Decimal("1250")
    assert round_to_nearest_ten(Decimal("1255.00")) == Decimal("1260")
    assert round_to_nearest_ten(Decimal("0")) == Decimal("0")
    assert round_to_nearest_ten(Decimal("1200004")) == Decimal("1200000")
    assert round_to_nearest_ten(Decimal("1200005")) == Decimal("1200010")


def test_age_category_on_fy_end_including_april_1_circular() -> None:
    fy_end = date(2026, 3, 31)
    # Born 1 Apr 1966 -> treated as 60 on 31 Mar 2026 (CBDT Circular 28/2016)
    assert determine_age_category(date(1966, 4, 1), fy_end) == "senior"
    # Born 2 Apr 1966 -> still 59 on 31 Mar 2026
    assert determine_age_category(date(1966, 4, 2), fy_end) == "below_60"
    # Born 1 Apr 1946 -> treated as 80 on 31 Mar 2026
    assert determine_age_category(date(1946, 4, 1), fy_end) == "super_senior"
    # Missing DOB -> None
    assert determine_age_category(None, fy_end) is None


def test_unsupported_financial_year_raises() -> None:
    with pytest.raises(UnsupportedFinancialYearError):
        get_tax_rules("2020-21")


# ---------------------------------------------------------------------------
# New Tax Regime FY 2025-26 independently verified tests
# ---------------------------------------------------------------------------


def test_new_regime_salary_12_75_lakh_zero_tax_after_rebate() -> None:
    # Gross salary 12,75,000 - 75,000 std ded = 12,00,000 taxable
    # Slab tax = 4L*0 + 4L*5%(20k) + 4L*10%(40k) = 60,000
    # 87A rebate = 60,000 -> final tax = 0
    bundle = TaxInputBundle(
        profile=_profile(),
        salaries=(SalaryRecordInput(gross_salary=Decimal("1275000")),),
    )
    res = calculate_regime_tax(bundle, "new")
    assert res.total_taxable_income == Decimal("1200000")
    assert res.normal_slab_tax == Decimal("60000.00")
    assert res.rebate.rebate_amount == Decimal("60000.00")
    assert res.final_tax_liability == Decimal("0")


def test_new_regime_marginal_relief_just_above_12_lakh() -> None:
    # Non-salaried income 12,10,000 -> excess = 10,000
    # Normal slab tax = 60,000 + 10,000*15%(1,500) = 61,500
    # Marginal relief = 61,500 - 10,000 = 51,500 -> tax after relief = 10,000
    # Cess 4% = 400 -> final tax = 10,400
    bundle = TaxInputBundle(
        profile=_profile(),
        other_incomes=(OtherIncomeRecordInput(category="fd_interest", amount=Decimal("1210000")),),
    )
    res = calculate_regime_tax(bundle, "new")
    assert res.normal_slab_tax == Decimal("61500.00")
    assert res.rebate.marginal_relief == Decimal("51500.00")
    assert res.tax_after_rebate == Decimal("10000.00")
    assert res.cess == Decimal("400.00")
    assert res.final_tax_liability == Decimal("10400")


def test_new_regime_above_marginal_relief_boundary_25_lakh_salary() -> None:
    # Gross salary 25,75,000 - 75,000 std ded = 25,00,000 taxable
    # 0-4L: 0 | 4-8L: 20,000 | 8-12L: 40,000 | 12-16L: 60,000
    # 16-20L: 80,000 | 20-24L: 1,00,000 | 24-25L: 30,000
    # Total slab tax = 3,30,000 | Cess 4% = 13,200 | Final = 3,43,200
    bundle = TaxInputBundle(
        profile=_profile(),
        salaries=(SalaryRecordInput(gross_salary=Decimal("2575000")),),
    )
    res = calculate_regime_tax(bundle, "new")
    assert res.normal_slab_tax == Decimal("330000.00")
    assert res.rebate.total_relief == Decimal("0.00")
    assert res.cess == Decimal("13200.00")
    assert res.final_tax_liability == Decimal("343200")


def test_new_regime_non_resident_no_87a_rebate() -> None:
    # NR with 10,00,000 FD interest -> slab tax 40,000, NO 87A rebate, cess 1,600 -> 41,600
    bundle = TaxInputBundle(
        profile=_profile(residential_status="non_resident"),
        other_incomes=(OtherIncomeRecordInput(category="fd_interest", amount=Decimal("1000000")),),
    )
    res = calculate_regime_tax(bundle, "new")
    assert res.rebate.eligible is False
    assert res.rebate.total_relief == Decimal("0.00")
    assert res.final_tax_liability == Decimal("41600")


def test_new_regime_ignores_old_deductions_but_allows_80ccd2() -> None:
    bundle = TaxInputBundle(
        profile=_profile(),
        salaries=(SalaryRecordInput(gross_salary=Decimal("1500000")),),
        deductions=DeductionInputs(
            sec_80c=Decimal("150000"),
            sec_80d=Decimal("25000"),
            sec_80ccd_2=Decimal("50000"),
        ),
    )
    res = calculate_regime_tax(bundle, "new")
    assert res.chapter_vi_a_deductions_allowed == Decimal("0.00")
    assert res.sec_80ccd_2_allowed == Decimal("50000.00")
    # 15,00,000 - 75,000 std ded - 50,000 (80CCD2) = 13,75,000
    assert res.total_taxable_income == Decimal("1375000")


# ---------------------------------------------------------------------------
# Old Tax Regime independently verified tests
# ---------------------------------------------------------------------------


def test_old_regime_age_categories() -> None:
    # Taxable income 10,00,000 (FD interest, no std deduction)
    # Below 60: 2.5L(0) + 2.5L*5%(12,500) + 5L*20%(1,00,000) = 1,12,500 -> +4% = 1,17,000
    res_young = calculate_regime_tax(
        TaxInputBundle(
            profile=_profile(dob=date(1990, 1, 1)),
            other_incomes=(OtherIncomeRecordInput("fd_interest", Decimal("1000000")),),
        ),
        "old",
    )
    assert res_young.age_category == "below_60"
    assert res_young.final_tax_liability == Decimal("117000")

    # Senior (60-79): 3L(0) + 2L*5%(10,000) + 5L*20%(1,00,000) = 1,10,000 -> +4% = 1,14,400
    res_senior = calculate_regime_tax(
        TaxInputBundle(
            profile=_profile(dob=date(1960, 1, 1)),
            other_incomes=(OtherIncomeRecordInput("fd_interest", Decimal("1000000")),),
        ),
        "old",
    )
    assert res_senior.age_category == "senior"
    assert res_senior.final_tax_liability == Decimal("114400")

    # Super senior (80+): 5L(0) + 5L*20%(1,00,000) = 1,00,000 -> +4% = 1,04,000
    res_super = calculate_regime_tax(
        TaxInputBundle(
            profile=_profile(dob=date(1940, 1, 1)),
            other_incomes=(OtherIncomeRecordInput("fd_interest", Decimal("1000000")),),
        ),
        "old",
    )
    assert res_super.age_category == "super_senior"
    assert res_super.final_tax_liability == Decimal("104000")


def test_old_regime_std_deduction_and_87a_rebate_at_5_5_lakh() -> None:
    # Gross salary 5,50,000 - 50,000 std ded = 5,00,000 -> slab tax 12,500 - 12,500 rebate = 0
    bundle = TaxInputBundle(
        profile=_profile(),
        salaries=(SalaryRecordInput(gross_salary=Decimal("550000")),),
    )
    res = calculate_regime_tax(bundle, "old")
    assert res.total_taxable_income == Decimal("500000")
    assert res.normal_slab_tax == Decimal("12500.00")
    assert res.rebate.rebate_amount == Decimal("12500.00")
    assert res.final_tax_liability == Decimal("0")


# ---------------------------------------------------------------------------
# Special-rate Capital Gains, Surcharge, Marginal Relief & Agricultural Income
# ---------------------------------------------------------------------------


def test_capital_gains_111a_112a_50aa_and_no_87a_rebate() -> None:
    bundle = TaxInputBundle(
        profile=_profile(),
        other_incomes=(OtherIncomeRecordInput("fd_interest", Decimal("300000")),),
        capital_gains=(
            # Listed equity held 6 months -> STCG 111A @ 20% (even if entered as ltcg!)
            CapitalGainRecordInput(
                asset_category="listed_equity",
                entered_gain_type="ltcg",
                purchase_date=date(2025, 4, 1),
                sale_date=date(2025, 10, 1),
                purchase_value=Decimal("100000"),
                sale_value=Decimal("200000"),
            ),
            # Equity MF held 2 years -> LTCG 112A @ 12.5% above 1,25,000
            CapitalGainRecordInput(
                asset_category="equity_mf",
                entered_gain_type="ltcg",
                purchase_date=date(2023, 1, 1),
                sale_date=date(2025, 8, 1),
                purchase_value=Decimal("100000"),
                sale_value=Decimal("325000"),  # 2,25,000 gain -> 1,00,000 taxable @ 12.5% = 12,500
            ),
            # Post-Apr 2023 Debt MF held 2.5 years -> deemed STCG u/s 50AA at slab rate!
            CapitalGainRecordInput(
                asset_category="debt_mf",
                entered_gain_type="ltcg",
                purchase_date=date(2023, 4, 15),
                sale_date=date(2025, 10, 15),
                purchase_value=Decimal("100000"),
                sale_value=Decimal("150000"),  # 50,000 added to normal income
            ),
        ),
    )
    res = calculate_regime_tax(bundle, "new")
    assert res.heads.stcg_111a == Decimal("100000.00")
    assert res.stcg_111a_tax == Decimal("20000.00")
    assert res.heads.ltcg_112a_exemption == Decimal("125000.00")
    assert res.heads.ltcg_112a_taxable == Decimal("100000.00")
    assert res.ltcg_112a_tax == Decimal("12500.00")
    assert res.heads.cg_slab_rate == Decimal("50000.00")
    # Rebate MUST NOT reduce special-rate tax (32,500)!
    assert res.tax_after_rebate == Decimal("32500.00")
    assert res.cess == Decimal("1300.00")
    assert res.final_tax_liability == Decimal("33800")
    # Should emit date-override warning for misclassified equity & 50AA debt MF
    assert len(res.warnings) >= 2


def test_surcharge_cap_new_vs_old_at_6_crore() -> None:
    bundle = TaxInputBundle(
        profile=_profile(),
        salaries=(SalaryRecordInput(gross_salary=Decimal("60075000")),),
    )
    new_res = calculate_regime_tax(bundle, "new")
    old_res = calculate_regime_tax(bundle, "old")
    # Above 5 Cr: New Regime caps surcharge at 25%; Old Regime applies 37%
    assert new_res.surcharge.applicable_rate_normal == Decimal("0.25")
    assert old_res.surcharge.applicable_rate_normal == Decimal("0.37")
    assert new_res.final_tax_liability < old_res.final_tax_liability


def test_surcharge_marginal_relief_just_above_50_lakh() -> None:
    # Taxable income 51,00,000 (FD interest, New Regime)
    # Tax at 50L: 4L*0 + 4L*5%(20k) + 4L*10%(40k) + 4L*15%(60k) + 4L*20%(80k)
    #             + 4L*25%(1,00k) + 26L*30%(7,80k) = 10,80,000
    # Tax at 51L: 10,80,000 + 30,000 = 11,10,000
    # 10% surcharge = 1,11,000 -> total 12,21,000
    # Max payable with marginal relief = 10,80,000 + 1,00,000 = 11,80,000
    # Net surcharge = 11,80,000 - 11,10,000 = 70,000
    # Cess 4% on 11,80,000 = 47,200 -> final = 12,27,200
    bundle = TaxInputBundle(
        profile=_profile(),
        other_incomes=(OtherIncomeRecordInput("fd_interest", Decimal("5100000")),),
    )
    res = calculate_regime_tax(bundle, "new")
    assert res.normal_slab_tax == Decimal("1110000.00")
    assert res.surcharge.gross_surcharge == Decimal("111000.00")
    assert res.surcharge.net_surcharge == Decimal("70000.00")
    assert res.surcharge.marginal_relief == Decimal("41000.00")
    assert res.cess == Decimal("47200.00")
    assert res.final_tax_liability == Decimal("1227200")


def test_house_property_rules_old_vs_new() -> None:
    bundle = TaxInputBundle(
        profile=_profile(),
        salaries=(SalaryRecordInput(gross_salary=Decimal("1000000")),),
        house_properties=(
            HousePropertyRecordInput(
                property_usage="self_occupied",
                ownership_share=Decimal("100"),
                gross_annual_rent=Decimal("0"),
                municipal_taxes_paid=Decimal("0"),
                home_loan_interest=Decimal("250000"),
            ),
        ),
    )
    old_res = calculate_regime_tax(bundle, "old")
    new_res = calculate_regime_tax(bundle, "new")
    # Old caps self-occupied interest loss at 2,00,000; New disallows it
    assert old_res.heads.house_property_taxable == Decimal("-200000.00")
    assert new_res.heads.house_property_taxable == Decimal("0.00")


def test_agricultural_partial_integration_applied() -> None:
    # Old Regime below 60: Non-agri 6,00,000 + Agri 1,00,000
    # Tax(7,00,000) = 52,500 | Tax(2,50,000 + 1,00,000 = 3,50,000) = 5,000
    # Normal slab tax = 52,500 - 5,000 = 47,500 | Cess 4% = 1,900 -> 49,400
    bundle = TaxInputBundle(
        profile=_profile(),
        other_incomes=(
            OtherIncomeRecordInput("fd_interest", Decimal("600000")),
            OtherIncomeRecordInput("agricultural", Decimal("100000")),
        ),
    )
    res = calculate_regime_tax(bundle, "old")
    assert res.agricultural_partial_integration_applied is True
    assert res.normal_slab_tax == Decimal("47500.00")
    assert res.final_tax_liability == Decimal("49400")


def test_business_income_flagged_with_warning() -> None:
    bundle = TaxInputBundle(
        profile=_profile(),
        other_incomes=(OtherIncomeRecordInput("business", Decimal("1500000")),),
    )
    comp = compare_regimes_from_bundle(bundle)
    assert len(comp.unsupported_flags) >= 1
    assert "44AD" in comp.unsupported_flags[0]


# ---------------------------------------------------------------------------
# Comparison outcomes
# ---------------------------------------------------------------------------


def test_comparison_old_lower_new_lower_and_equal() -> None:
    # Old lower when verified deductions are large enough
    old_wins = compare_regimes_from_bundle(
        TaxInputBundle(
            profile=_profile(),
            salaries=(SalaryRecordInput(Decimal("1600000")),),
            deductions=DeductionInputs(
                sec_80c=Decimal("150000"),
                sec_80d=Decimal("50000"),
                hra_exemption=Decimal("400000"),
            ),
        )
    )
    assert old_wins.lower_tax_regime == "old"

    # New lower with no Chapter VI-A deductions
    new_wins = compare_regimes_from_bundle(
        TaxInputBundle(
            profile=_profile(),
            salaries=(SalaryRecordInput(Decimal("1200000")),),
        )
    )
    assert new_wins.lower_tax_regime == "new"

    # Equal at ₹0 taxable income
    equal_comp = compare_regimes_from_bundle(
        TaxInputBundle(
            profile=_profile(),
            other_incomes=(OtherIncomeRecordInput("savings_interest", Decimal("50000")),),
        )
    )
    assert equal_comp.lower_tax_regime == "equal"
    assert equal_comp.tax_difference == Decimal("0.00")


# ---------------------------------------------------------------------------
# Route, persistence, stale detection & security tests
# ---------------------------------------------------------------------------


def test_tax_routes_require_login(client: FlaskClient) -> None:
    for path in ("/tax/", "/tax/comparison", "/tax/history"):
        resp = client.get(path, follow_redirects=False)
        assert resp.status_code == 302
        assert "/auth/login" in resp.headers["Location"]


def test_save_calculation_stale_detection_and_user_isolation(app: Flask) -> None:
    client_a = app.test_client()
    client_b = app.test_client()

    user_a_id = _register_and_login(app, client_a, email="a.tax@example.com")
    _register_and_login(app, client_b, email="b.tax@example.com")

    with app.app_context():
        db.session.add(
            SalaryIncome(
                user_id=user_a_id,
                financial_year="2025-26",
                employer_name="Acme",
                basic_salary=Decimal("1200000.00"),
            )
        )
        db.session.commit()

    # Save calculation for User A
    tok_a = _extract_csrf(client_a, "/tax/")
    post_resp = client_a.post(
        "/tax/",
        data={"csrf_token": tok_a, "fy": "2025-26", "regime": "both"},
        follow_redirects=False,
    )
    assert post_resp.status_code == 302
    assert "/tax/results/" in post_resp.headers["Location"]

    with app.app_context():
        calc = TaxCalculation.query.filter_by(user_id=user_a_id).first()
        assert calc is not None
        assert calc.new_tax_liability == Decimal("0")
        calc_id = calc.id

    # User B cannot view or delete User A's tax calculation
    assert client_b.get(f"/tax/results/{calc_id}").status_code == 403
    tok_b = _extract_csrf(client_b, "/tax/history")
    assert (
        client_b.post(
            f"/tax/results/{calc_id}/delete",
            data={"csrf_token": tok_b},
        ).status_code
        == 403
    )

    # Modify User A's salary -> snapshot becomes flagged as Outdated
    with app.app_context():
        sal = SalaryIncome.query.filter_by(user_id=user_a_id).first()
        sal.basic_salary = Decimal("1800000.00")
        db.session.commit()

    detail_body = client_a.get(f"/tax/results/{calc_id}").get_data(as_text=True)
    assert "Outdated Snapshot" in detail_body

    hist_body = client_a.get("/tax/history").get_data(as_text=True)
    assert "Outdated" in hist_body


def test_cess_helper_standalone() -> None:
    assert calculate_cess(Decimal("100000.00"), Decimal("0.04")) == Decimal("4000.00")
    assert calculate_cess(Decimal("0.00"), Decimal("0.04")) == Decimal("0.00")
