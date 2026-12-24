"""Tax Analytics service reusing Phases 3, 4, and 5 exclusively (Phase 7).

Never reimplements tax formulas or fabricates financial data. Every monetary
figure comes straight from the database records and the Phase 4/5 engines.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from app.models.income import (
    CapitalGain,
    HousePropertyIncome,
    OtherIncome,
    SalaryIncome,
)
from app.models.report import GeneratedReport
from app.models.user import User
from app.services.tax_optimisation_service import build_optimisation_report
from app.utils.financial_year import (
    SUPPORTED_FINANCIAL_YEARS,
    ZERO_MONEY,
    format_ay_label,
    format_fy_label,
    to_decimal,
)


def _float_2(value: Decimal | int | float) -> float:
    return float(to_decimal(value))


def build_analytics_payload(user: User, financial_year: str) -> dict[str, Any]:
    """Build complete verified analytics JSON for dashboard cards and Chart.js."""
    opt_report = build_optimisation_report(user, financial_year)
    comp = opt_report.baseline
    ded = opt_report.deduction_summary
    old_r = comp.old_result
    new_r = comp.new_result

    # 1. Income Analytics (using Phase 4 computed heads, NOT blindly summing raw receipts)
    gross_salary = old_r.heads.gross_salary
    business_prof = old_r.heads.business_professional_amount
    house_prop_taxable_new = new_r.heads.house_property_taxable
    house_prop_gross_entered = max(old_r.heads.house_property_raw_total, ZERO_MONEY)
    cg_total_net = max(
        old_r.heads.stcg_111a
        + old_r.heads.ltcg_112a_gross
        + old_r.heads.ltcg_112_taxable
        + old_r.heads.cg_slab_rate,
        ZERO_MONEY,
    )
    other_sources_total = to_decimal(
        old_r.heads.other_sources_slab
        + old_r.heads.dividend_income
        + old_r.heads.family_pension_deduction  # gross family pension included in other
    )

    gross_total_income_entered = to_decimal(
        gross_salary + business_prof + house_prop_gross_entered + cg_total_net + other_sources_total
    )

    income_series = [
        {"key": "salary", "label": "Salary (Gross)", "amount": str(gross_salary), "value": _float_2(gross_salary)},
        {"key": "business", "label": "Business / Professional", "amount": str(business_prof), "value": _float_2(business_prof)},
        {"key": "house_property", "label": "House Property (Gross +ve)", "amount": str(house_prop_gross_entered), "value": _float_2(house_prop_gross_entered)},
        {"key": "capital_gains", "label": "Capital Gains (Gross +ve)", "amount": str(cg_total_net), "value": _float_2(cg_total_net)},
        {"key": "other", "label": "Other Sources", "amount": str(other_sources_total), "value": _float_2(other_sources_total)},
    ]

    # 2. Historical Multi-FY Income Trend (4 single-pass queries instead of 16!)
    fy_totals: dict[str, Decimal] = {}
    fy_seen: set[str] = set()
    for r in SalaryIncome.query.filter_by(user_id=user.id).all():
        fy_seen.add(r.financial_year)
        fy_totals[r.financial_year] = fy_totals.get(r.financial_year, ZERO_MONEY) + r.gross_salary
    for r in OtherIncome.query.filter_by(user_id=user.id).all():
        fy_seen.add(r.financial_year)
        fy_totals[r.financial_year] = fy_totals.get(r.financial_year, ZERO_MONEY) + to_decimal(r.amount)
    for r in HousePropertyIncome.query.filter_by(user_id=user.id).all():
        fy_seen.add(r.financial_year)
        fy_totals[r.financial_year] = fy_totals.get(r.financial_year, ZERO_MONEY) + r.gross_rent_share
    for r in CapitalGain.query.filter_by(user_id=user.id).all():
        fy_seen.add(r.financial_year)
        fy_totals[r.financial_year] = fy_totals.get(r.financial_year, ZERO_MONEY) + max(r.raw_gain_loss, ZERO_MONEY)

    trend_points: list[dict[str, Any]] = []
    for fy_opt in SUPPORTED_FINANCIAL_YEARS:
        if fy_opt.code not in fy_seen:
            continue
        fy_total = to_decimal(fy_totals.get(fy_opt.code, ZERO_MONEY))
        trend_points.append(
            {
                "fy": fy_opt.code,
                "label": fy_opt.fy_label,
                "amount": str(fy_total),
                "value": _float_2(fy_total),
            }
        )

    # 3. Deduction Analytics (strictly distinguishing claimed vs Old/New eligible)
    deduction_series = [
        {
            "section": s.section,
            "label": s.label,
            "claimed": str(s.claimed),
            "claimed_val": _float_2(s.claimed),
            "eligible_old": str(s.eligible_old),
            "eligible_old_val": _float_2(s.eligible_old),
            "eligible_new": str(s.eligible_new),
            "eligible_new_val": _float_2(s.eligible_new),
            "limit_old": str(s.limit_old) if s.limit_old is not None else None,
            "remaining_old": str(s.remaining_old) if s.remaining_old is not None else None,
            "new_regime_allowed": s.new_regime_allowed,
            "note": s.note,
        }
        for s in ded.section_summaries
    ]

    # 4. Regime Comparison Analytics (exact Phase 4 final liability figures)
    tax_comparison = {
        "lower_tax_regime": comp.lower_tax_regime,
        "tax_difference": str(comp.tax_difference),
        "explanation": comp.explanation,
        "old": {
            "taxable_income": str(old_r.total_taxable_income),
            "eligible_deductions": str(ded.total_eligible_old),
            "std_deduction": str(old_r.heads.standard_deduction_salary),
            "slab_tax": str(old_r.normal_slab_tax),
            "special_rate_tax": str(old_r.special_rate_tax_total),
            "rebate_87a": str(old_r.rebate.total_relief),
            "surcharge": str(old_r.surcharge.net_surcharge),
            "cess": str(old_r.cess),
            "final_tax": str(old_r.final_tax_liability),
            "final_tax_val": _float_2(old_r.final_tax_liability),
        },
        "new": {
            "taxable_income": str(new_r.total_taxable_income),
            "eligible_deductions": str(ded.total_eligible_new),
            "std_deduction": str(new_r.heads.standard_deduction_salary),
            "slab_tax": str(new_r.normal_slab_tax),
            "special_rate_tax": str(new_r.special_rate_tax_total),
            "rebate_87a": str(new_r.rebate.total_relief),
            "surcharge": str(new_r.surcharge.net_surcharge),
            "cess": str(new_r.cess),
            "final_tax": str(new_r.final_tax_liability),
            "final_tax_val": _float_2(new_r.final_tax_liability),
        },
    }

    # 5. Tax-Saving Insights (from Phase 5 optimisation service)
    insights = [
        {
            "section": i.section,
            "title": i.title,
            "remaining_limit": str(i.remaining_limit),
            "potential_old_tax_saving": str(i.potential_old_tax_saving),
            "message": i.message,
        }
        for i in opt_report.insights
    ]

    recent_reports = (
        GeneratedReport.query.filter_by(user_id=user.id)
        .order_by(GeneratedReport.created_at.desc())
        .limit(5)
        .all()
    )

    return {
        "financial_year": comp.financial_year,
        "fy_label": format_fy_label(comp.financial_year),
        "ay_label": format_ay_label(comp.financial_year),
        "rules_version": comp.rules_version,
        "has_income_records": comp.has_income_records,
        "summary_cards": {
            "gross_income": str(gross_total_income_entered),
            "total_eligible_deductions_old": str(ded.total_eligible_old),
            "total_eligible_deductions_new": str(ded.total_eligible_new),
            "old_taxable_income": str(old_r.total_taxable_income),
            "new_taxable_income": str(new_r.total_taxable_income),
            "old_tax_liability": str(old_r.final_tax_liability),
            "new_tax_liability": str(new_r.final_tax_liability),
            "lower_tax_regime": comp.lower_tax_regime,
            "estimated_savings": str(comp.tax_difference),
            "house_property_new": str(house_prop_taxable_new),
        },
        "income_analytics": {
            "series": income_series,
            "has_data": any(item["value"] > 0 for item in income_series),
            "trend": trend_points,
            "has_trend": len(trend_points) >= 2,
        },
        "deduction_analytics": {
            "series": deduction_series,
            "has_data": any(item["claimed_val"] > 0 for item in deduction_series),
            "total_claimed": str(ded.total_claimed),
            "total_eligible_old": str(ded.total_eligible_old),
            "total_eligible_new": str(ded.total_eligible_new),
        },
        "tax_comparison": tax_comparison,
        "insights": insights,
        "warnings": list(comp.warnings),
        "unsupported_flags": list(comp.unsupported_flags),
        "recent_reports": [
            {
                "id": r.id,
                "title": r.title,
                "financial_year": r.financial_year,
                "created_at": r.created_at.strftime("%d %b %Y, %H:%M"),
                "status": r.status,
            }
            for r in recent_reports
        ],
    }
