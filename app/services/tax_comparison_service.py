"""Service bridging Phase 2/3 database records with the pure Phase 4 tax engine.

Handles:
- Building ``TaxInputBundle`` from the authenticated user's profile and records
- Comparing Old vs New Tax Regimes on identical verified inputs
- Computing deterministic ``source_fingerprint`` hashes to detect outdated results
- Persisting and retrieving user-isolated ``TaxCalculation`` snapshots
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any

from flask import abort
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models.deduction import Deduction
from app.models.income import (
    CapitalGain,
    HousePropertyIncome,
    OtherIncome,
    SalaryIncome,
)
from app.models.tax import TaxCalculation
from app.models.user import User
from app.services.authorization import ensure_owner
from app.services.eligibility_service import aggregate_deductions
from app.services.tax_engine import (
    CapitalGainRecordInput,
    DeductionInputs,
    HousePropertyRecordInput,
    OtherIncomeRecordInput,
    RegimeTaxResult,
    SalaryRecordInput,
    TaxInputBundle,
    TaxpayerProfile,
    calculate_regime_tax,
    get_tax_rules,
)
from app.utils.financial_year import to_decimal

RECOMMENDATION_DISCLAIMER = (
    "Based on the information currently entered, this regime produces a lower "
    "estimated tax liability."
)


class TaxComparisonError(Exception):
    """Safe domain error raised when persisting or running tax comparisons."""


@dataclass(frozen=True)
class RegimeComparison:
    """Side-by-side Old vs New Regime comparison outcome."""

    financial_year: str
    assessment_year: str
    rules_version: str
    old_result: RegimeTaxResult
    new_result: RegimeTaxResult
    lower_tax_regime: str  # 'old', 'new', or 'equal'
    tax_difference: Decimal
    explanation: str
    source_fingerprint: str
    has_income_records: bool
    deductions_notice: str
    warnings: tuple[str, ...]
    unsupported_flags: tuple[str, ...]


def build_user_tax_bundle(
    user: User,
    financial_year: str,
    deductions: DeductionInputs | None = None,
) -> tuple[TaxInputBundle, str, bool]:
    """Load the user's profile + FY income + Phase 5 deductions into ``TaxInputBundle``."""
    salaries_db = (
        SalaryIncome.query.filter_by(user_id=user.id, financial_year=financial_year)
        .order_by(SalaryIncome.id.asc())
        .all()
    )
    others_db = (
        OtherIncome.query.filter_by(user_id=user.id, financial_year=financial_year)
        .order_by(OtherIncome.id.asc())
        .all()
    )
    properties_db = (
        HousePropertyIncome.query.filter_by(user_id=user.id, financial_year=financial_year)
        .order_by(HousePropertyIncome.id.asc())
        .all()
    )
    cgs_db = (
        CapitalGain.query.filter_by(user_id=user.id, financial_year=financial_year)
        .order_by(CapitalGain.id.asc())
        .all()
    )
    deductions_db = (
        Deduction.query.filter_by(user_id=user.id, financial_year=financial_year)
        .order_by(Deduction.id.asc())
        .all()
    )

    has_records = bool(salaries_db or others_db or properties_db or cgs_db)

    profile = TaxpayerProfile(
        full_name=user.full_name,
        date_of_birth=user.date_of_birth,
        residential_status=user.residential_status,
        employment_type=user.employment_type,
        financial_year=financial_year,
    )

    salary_inputs = tuple(
        SalaryRecordInput(
            gross_salary=r.gross_salary,
            employer_contributions=to_decimal(r.employer_contributions),
        )
        for r in salaries_db
    )
    other_inputs = tuple(
        OtherIncomeRecordInput(
            category=r.category,
            amount=to_decimal(r.amount),
            source_name=r.source_name,
        )
        for r in others_db
    )
    property_inputs = tuple(
        HousePropertyRecordInput(
            property_usage=r.property_usage,
            ownership_share=to_decimal(r.ownership_share),
            gross_annual_rent=to_decimal(r.gross_annual_rent),
            municipal_taxes_paid=to_decimal(r.municipal_taxes_paid),
            home_loan_interest=to_decimal(r.home_loan_interest),
            property_description=r.property_description,
        )
        for r in properties_db
    )
    cg_inputs = tuple(
        CapitalGainRecordInput(
            asset_category=r.asset_category,
            entered_gain_type=r.gain_type,
            purchase_date=r.purchase_date,
            sale_date=r.sale_date,
            purchase_value=to_decimal(r.purchase_value),
            sale_value=to_decimal(r.sale_value),
            eligible_expenses=to_decimal(r.eligible_expenses),
            asset_description=r.asset_description,
        )
        for r in cgs_db
    )

    if deductions is not None:
        active_deductions = deductions
    elif deductions_db:
        basic_da = to_decimal(
            sum(
                (to_decimal(s.basic_salary) + to_decimal(s.dearness_allowance) for s in salaries_db),
                Decimal("0.00"),
            )
        )
        savings_int = to_decimal(
            sum(
                (to_decimal(o.amount) for o in others_db if o.category == "savings_interest"),
                Decimal("0.00"),
            )
        )
        deposit_int = to_decimal(
            sum(
                (
                    to_decimal(o.amount)
                    for o in others_db
                    if o.category in ("savings_interest", "fd_interest", "rd_interest")
                ),
                Decimal("0.00"),
            )
        )
        agg = aggregate_deductions(
            deductions_db,
            date_of_birth=user.date_of_birth,
            residential_status=user.residential_status,
            employment_type=user.employment_type,
            salary_basic_da=basic_da,
            savings_interest_income=savings_int,
            senior_deposit_interest_income=deposit_int,
        )
        active_deductions = agg.old_inputs
    else:
        active_deductions = DeductionInputs()

    fingerprint_payload = {
        "fy": financial_year,
        "dob": user.date_of_birth.isoformat() if user.date_of_birth else None,
        "residential_status": user.residential_status,
        "employment_type": user.employment_type,
        "salaries": [
            (str(s.gross_salary), str(s.employer_contributions)) for s in salary_inputs
        ],
        "others": [(o.category, str(o.amount)) for o in other_inputs],
        "properties": [
            (
                p.property_usage,
                str(p.ownership_share),
                str(p.gross_annual_rent),
                str(p.municipal_taxes_paid),
                str(p.home_loan_interest),
            )
            for p in property_inputs
        ],
        "cgs": [
            (
                c.asset_category,
                c.entered_gain_type,
                c.purchase_date.isoformat(),
                c.sale_date.isoformat(),
                str(c.purchase_value),
                str(c.sale_value),
                str(c.eligible_expenses),
            )
            for c in cg_inputs
        ],
        "deductions": {
            "80c": str(active_deductions.sec_80c),
            "80d": str(active_deductions.sec_80d),
            "80ccd_1b": str(active_deductions.sec_80ccd_1b),
            "80ccd_2": str(active_deductions.sec_80ccd_2),
            "80e": str(active_deductions.sec_80e),
            "80g": str(active_deductions.sec_80g),
            "80tta_80ttb": str(active_deductions.sec_80tta_80ttb),
            "hra": str(active_deductions.hra_exemption),
            "other": str(active_deductions.other_deductions),
            "ids": [
                (d.id, str(d.amount_paid), str(d.eligible_amount))
                for d in deductions_db
            ],
        },
    }
    fingerprint = hashlib.sha256(
        json.dumps(fingerprint_payload, sort_keys=True).encode("utf-8")
    ).hexdigest()

    bundle = TaxInputBundle(
        profile=profile,
        salaries=salary_inputs,
        other_incomes=other_inputs,
        house_properties=property_inputs,
        capital_gains=cg_inputs,
        deductions=active_deductions,
    )
    return bundle, fingerprint, has_records


def compare_regimes_from_bundle(
    bundle: TaxInputBundle,
    source_fingerprint: str = "",
    has_income_records: bool = True,
    new_regime_deductions: DeductionInputs | None = None,
) -> RegimeComparison:
    """Calculate and compare Old and New Tax Regimes on the same ``TaxInputBundle``."""
    rules = get_tax_rules(bundle.profile.financial_year)
    old_res = calculate_regime_tax(bundle, "old", rules=rules)
    new_bundle = (
        replace(bundle, deductions=new_regime_deductions)
        if new_regime_deductions is not None
        else bundle
    )
    new_res = calculate_regime_tax(new_bundle, "new", rules=rules)

    if old_res.final_tax_liability < new_res.final_tax_liability:
        lower = "old"
        diff = new_res.final_tax_liability - old_res.final_tax_liability
    elif new_res.final_tax_liability < old_res.final_tax_liability:
        lower = "new"
        diff = old_res.final_tax_liability - new_res.final_tax_liability
    else:
        lower = "equal"
        diff = Decimal("0.00")

    if lower == "equal":
        explanation = (
            "Based on the information currently entered, both tax regimes produce "
            "the same estimated tax liability."
        )
    else:
        explanation = RECOMMENDATION_DISCLAIMER

    has_any_deduction = (
        old_res.total_deductions_applied > 0
        or old_res.heads.hra_exemption_applied > 0
        or new_res.total_deductions_applied > 0
    )
    if has_any_deduction:
        deductions_notice = (
            "Eligible deductions from Phase 5 Deduction Management have been applied "
            "according to each regime's statutory restrictions. Verify supporting records "
            "before filing."
        )
    else:
        deductions_notice = (
            "No eligible Chapter VI-A deductions or HRA exemptions are currently recorded. "
            "Add entries under Deductions to include them in your estimate."
        )

    combined_warnings = tuple(
        dict.fromkeys(list(old_res.warnings) + list(new_res.warnings))
    )
    combined_unsupported = tuple(
        dict.fromkeys(list(old_res.unsupported_flags) + list(new_res.unsupported_flags))
    )

    return RegimeComparison(
        financial_year=rules.financial_year,
        assessment_year=rules.assessment_year,
        rules_version=rules.rules_version,
        old_result=old_res,
        new_result=new_res,
        lower_tax_regime=lower,
        tax_difference=to_decimal(diff),
        explanation=explanation,
        source_fingerprint=source_fingerprint,
        has_income_records=has_income_records,
        deductions_notice=deductions_notice,
        warnings=combined_warnings,
        unsupported_flags=combined_unsupported,
    )


def _serialise_regime(res: RegimeTaxResult) -> dict[str, Any]:
    return {
        "regime": res.regime,
        "age_category": res.age_category,
        "residential_status": res.residential_status,
        "gross_salary": str(res.heads.gross_salary),
        "standard_deduction_salary": str(res.heads.standard_deduction_salary),
        "hra_exemption_applied": str(res.heads.hra_exemption_applied),
        "net_salary": str(res.heads.net_salary),
        "employer_contributions_noted": str(res.heads.employer_contributions_noted),
        "house_property_raw_total": str(res.heads.house_property_raw_total),
        "house_property_taxable": str(res.heads.house_property_taxable),
        "house_property_loss_disallowed": str(res.heads.house_property_loss_disallowed),
        "other_sources_slab": str(res.heads.other_sources_slab),
        "dividend_income": str(res.heads.dividend_income),
        "family_pension_gross": str(res.heads.family_pension_gross),
        "family_pension_deduction": str(res.heads.family_pension_deduction),
        "business_professional_amount": str(res.heads.business_professional_amount),
        "agricultural_income": str(res.heads.agricultural_income),
        "stcg_111a": str(res.heads.stcg_111a),
        "ltcg_112a_gross": str(res.heads.ltcg_112a_gross),
        "ltcg_112a_exemption": str(res.heads.ltcg_112a_exemption),
        "ltcg_112a_taxable": str(res.heads.ltcg_112a_taxable),
        "ltcg_112_taxable": str(res.heads.ltcg_112_taxable),
        "cg_slab_rate": str(res.heads.cg_slab_rate),
        "cg_loss_excluded": str(res.heads.cg_loss_excluded),
        "chapter_vi_a_deductions_allowed": str(res.chapter_vi_a_deductions_allowed),
        "sec_80ccd_2_allowed": str(res.sec_80ccd_2_allowed),
        "total_deductions_applied": str(res.total_deductions_applied),
        "normal_taxable_income": str(res.normal_taxable_income),
        "special_rate_taxable_income": str(res.special_rate_taxable_income),
        "total_taxable_income": str(res.total_taxable_income),
        "normal_slab_tax": str(res.normal_slab_tax),
        "agricultural_partial_integration_applied": res.agricultural_partial_integration_applied,
        "stcg_111a_tax": str(res.stcg_111a_tax),
        "ltcg_112a_tax": str(res.ltcg_112a_tax),
        "ltcg_112_tax": str(res.ltcg_112_tax),
        "special_rate_tax_total": str(res.special_rate_tax_total),
        "tax_before_rebate": str(res.tax_before_rebate),
        "rebate_87a": str(res.rebate.rebate_amount),
        "rebate_marginal_relief": str(res.rebate.marginal_relief),
        "rebate_total_relief": str(res.rebate.total_relief),
        "rebate_explanation": res.rebate.explanation,
        "tax_after_rebate": str(res.tax_after_rebate),
        "surcharge_gross": str(res.surcharge.gross_surcharge),
        "surcharge_marginal_relief": str(res.surcharge.marginal_relief),
        "surcharge_net": str(res.surcharge.net_surcharge),
        "surcharge_explanation": res.surcharge.explanation,
        "cess": str(res.cess),
        "tax_unrounded": str(res.tax_unrounded),
        "final_tax_liability": str(res.final_tax_liability),
        "slab_breakdown": [
            {
                "label": s.label,
                "rate_pct": f"{int(s.rate * 100)}%",
                "taxable_amount": str(s.taxable_amount),
                "tax_amount": str(s.tax_amount),
            }
            for s in res.slab_breakdown
        ],
        "warnings": list(res.warnings),
        "unsupported_flags": list(res.unsupported_flags),
    }


def save_tax_calculation(
    user_id: int,
    comparison: RegimeComparison,
    selected_regime: str = "both",
) -> TaxCalculation:
    """Persist an auditable snapshot of ``comparison`` for ``user_id``."""
    payload = {
        "old": _serialise_regime(comparison.old_result),
        "new": _serialise_regime(comparison.new_result),
        "explanation": comparison.explanation,
        "deductions_notice": comparison.deductions_notice,
        "warnings": list(comparison.warnings),
        "unsupported_flags": list(comparison.unsupported_flags),
        "has_income_records": comparison.has_income_records,
    }

    calc = TaxCalculation(
        user_id=user_id,
        financial_year=comparison.financial_year,
        assessment_year=comparison.assessment_year,
        rules_version=comparison.rules_version,
        selected_regime=selected_regime,
        old_taxable_income=comparison.old_result.total_taxable_income,
        new_taxable_income=comparison.new_result.total_taxable_income,
        old_tax_liability=comparison.old_result.final_tax_liability,
        new_tax_liability=comparison.new_result.final_tax_liability,
        lower_tax_regime=comparison.lower_tax_regime,
        tax_difference=comparison.tax_difference,
        source_fingerprint=comparison.source_fingerprint,
        breakdown_json=json.dumps(payload),
    )

    try:
        db.session.add(calc)
        db.session.commit()
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise TaxComparisonError(
            "Unable to save the tax calculation right now. Please try again."
        ) from exc

    return calc


def get_calculation_for_user(calc_id: int, user_id: int) -> TaxCalculation:
    """Fetch a saved tax calculation and strictly verify ownership."""
    calc = db.session.get(TaxCalculation, calc_id)
    if calc is None:
        abort(404)
    ensure_owner(calc.user_id, acting_user_id=user_id)
    return calc
