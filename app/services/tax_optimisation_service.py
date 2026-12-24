"""Tax Optimisation & temporary scenario comparison service (Phase 5).

Reuses the Phase 4 tax calculation engine exclusively — never duplicates tax
calculation logic and never mutates saved user records during scenarios.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal

from app.models.user import User
from app.services.deduction_service import get_user_deduction_summary
from app.services.eligibility_service import (
    AggregatedDeductions,
    LIMIT_80CCE,
    LIMIT_80CCD_1B,
)
from app.services.tax_comparison_service import (
    RegimeComparison,
    build_user_tax_bundle,
    compare_regimes_from_bundle,
)
from app.services.tax_engine import DeductionInputs
from app.utils.financial_year import ZERO_MONEY, to_decimal


@dataclass(frozen=True)
class OptimisationInsight:
    """Educational, risk-aware unused deduction limit insight."""

    section: str
    title: str
    remaining_limit: Decimal
    potential_old_tax_saving: Decimal
    message: str


@dataclass(frozen=True)
class OptimisationReport:
    """Complete optimisation analysis using current records + optional scenario."""

    financial_year: str
    baseline: RegimeComparison
    deduction_summary: AggregatedDeductions
    insights: tuple[OptimisationInsight, ...]
    scenario_applied: bool
    scenario_comparison: RegimeComparison | None
    scenario_old_saving: Decimal
    scenario_new_saving: Decimal


def build_optimisation_report(
    user: User,
    financial_year: str,
    *,
    extra_80c: Decimal = ZERO_MONEY,
    extra_80d: Decimal = ZERO_MONEY,
    extra_80ccd_1b: Decimal = ZERO_MONEY,
    extra_80ccd_2: Decimal = ZERO_MONEY,
    extra_hra: Decimal = ZERO_MONEY,
    extra_other: Decimal = ZERO_MONEY,
) -> OptimisationReport:
    """Build an educational tax-optimisation report reusing the Phase 4 engine."""
    _, summary = get_user_deduction_summary(user, financial_year)
    base_bundle, base_fp, has_income = build_user_tax_bundle(
        user, financial_year, deductions=summary.old_inputs
    )
    baseline = compare_regimes_from_bundle(
        base_bundle,
        source_fingerprint=base_fp,
        has_income_records=has_income,
        new_regime_deductions=summary.new_inputs,
    )

    insights: list[OptimisationInsight] = []

    if has_income:
        # 1. Remaining Section 80CCE (80C) headroom
        if summary.sec_80cce_remaining > ZERO_MONEY:
            hypothetical_old = DeductionInputs(
                sec_80c=min(summary.old_inputs.sec_80c + summary.sec_80cce_remaining, LIMIT_80CCE),
                sec_80d=summary.old_inputs.sec_80d,
                sec_80ccd_1b=summary.old_inputs.sec_80ccd_1b,
                sec_80ccd_2=summary.old_inputs.sec_80ccd_2,
                sec_80e=summary.old_inputs.sec_80e,
                sec_80g=summary.old_inputs.sec_80g,
                sec_80tta_80ttb=summary.old_inputs.sec_80tta_80ttb,
                hra_exemption=summary.old_inputs.hra_exemption,
                other_deductions=summary.old_inputs.other_deductions,
            )
            test_comp = compare_regimes_from_bundle(
                replace(base_bundle, deductions=hypothetical_old),
                new_regime_deductions=summary.new_inputs,
            )
            saving = to_decimal(
                max(
                    baseline.old_result.final_tax_liability
                    - test_comp.old_result.final_tax_liability,
                    ZERO_MONEY,
                )
            )
            insights.append(
                OptimisationInsight(
                    section="80C",
                    title="Unused Section 80C / 80CCE Limit",
                    remaining_limit=summary.sec_80cce_remaining,
                    potential_old_tax_saving=saving,
                    message=(
                        "If you have additional eligible Section 80C investments, you may be able "
                        "to use the remaining limit under the Old Regime. Check your liquidity, "
                        "lock-in period, and financial risk before making any investment."
                    ),
                )
            )

        # 2. Remaining Section 80CCD(1B) headroom
        rem_1b = to_decimal(max(LIMIT_80CCD_1B - summary.old_inputs.sec_80ccd_1b, ZERO_MONEY))
        if rem_1b > ZERO_MONEY:
            hypothetical_1b = DeductionInputs(
                sec_80c=summary.old_inputs.sec_80c,
                sec_80d=summary.old_inputs.sec_80d,
                sec_80ccd_1b=LIMIT_80CCD_1B,
                sec_80ccd_2=summary.old_inputs.sec_80ccd_2,
                sec_80e=summary.old_inputs.sec_80e,
                sec_80g=summary.old_inputs.sec_80g,
                sec_80tta_80ttb=summary.old_inputs.sec_80tta_80ttb,
                hra_exemption=summary.old_inputs.hra_exemption,
                other_deductions=summary.old_inputs.other_deductions,
            )
            test_comp = compare_regimes_from_bundle(
                replace(base_bundle, deductions=hypothetical_1b),
                new_regime_deductions=summary.new_inputs,
            )
            saving = to_decimal(
                max(
                    baseline.old_result.final_tax_liability
                    - test_comp.old_result.final_tax_liability,
                    ZERO_MONEY,
                )
            )
            insights.append(
                OptimisationInsight(
                    section="80CCD(1B)",
                    title="Unused Additional NPS Limit",
                    remaining_limit=rem_1b,
                    potential_old_tax_saving=saving,
                    message=(
                        "An additional NPS Tier-I contribution of up to ₹50,000 is deductible "
                        "only under the Old Regime. Consider retirement lock-in rules and market "
                        "exposure before contributing solely for tax savings."
                    ),
                )
            )

        # 3. Remaining Section 80D headroom
        if summary.sec_80d_remaining > ZERO_MONEY:
            hypothetical_80d = DeductionInputs(
                sec_80c=summary.old_inputs.sec_80c,
                sec_80d=summary.old_inputs.sec_80d + summary.sec_80d_remaining,
                sec_80ccd_1b=summary.old_inputs.sec_80ccd_1b,
                sec_80ccd_2=summary.old_inputs.sec_80ccd_2,
                sec_80e=summary.old_inputs.sec_80e,
                sec_80g=summary.old_inputs.sec_80g,
                sec_80tta_80ttb=summary.old_inputs.sec_80tta_80ttb,
                hra_exemption=summary.old_inputs.hra_exemption,
                other_deductions=summary.old_inputs.other_deductions,
            )
            test_comp = compare_regimes_from_bundle(
                replace(base_bundle, deductions=hypothetical_80d),
                new_regime_deductions=summary.new_inputs,
            )
            saving = to_decimal(
                max(
                    baseline.old_result.final_tax_liability
                    - test_comp.old_result.final_tax_liability,
                    ZERO_MONEY,
                )
            )
            insights.append(
                OptimisationInsight(
                    section="80D",
                    title="Unused Health Insurance Limit",
                    remaining_limit=summary.sec_80d_remaining,
                    potential_old_tax_saving=saving,
                    message=(
                        "Eligible health insurance premiums and preventive check-ups (within the "
                        "₹5,000 sub-limit) qualify under the Old Regime only. Choose cover based "
                        "on healthcare needs rather than tax impact alone."
                    ),
                )
            )

    # Optional temporary scenario comparison (NEVER modifies saved records)
    scenario_applied = any(
        val > ZERO_MONEY
        for val in (
            extra_80c,
            extra_80d,
            extra_80ccd_1b,
            extra_80ccd_2,
            extra_hra,
            extra_other,
        )
    )
    scenario_comp: RegimeComparison | None = None
    scenario_old_saving = ZERO_MONEY
    scenario_new_saving = ZERO_MONEY

    if scenario_applied and has_income:
        sc_old = DeductionInputs(
            sec_80c=to_decimal(min(summary.old_inputs.sec_80c + extra_80c, LIMIT_80CCE)),
            sec_80d=to_decimal(
                min(
                    summary.old_inputs.sec_80d + extra_80d,
                    summary.sec_80d_self_limit + summary.sec_80d_parents_limit,
                )
            ),
            sec_80ccd_1b=to_decimal(
                min(summary.old_inputs.sec_80ccd_1b + extra_80ccd_1b, LIMIT_80CCD_1B)
            ),
            sec_80ccd_2=to_decimal(summary.old_inputs.sec_80ccd_2 + extra_80ccd_2),
            sec_80e=summary.old_inputs.sec_80e,
            sec_80g=summary.old_inputs.sec_80g,
            sec_80tta_80ttb=summary.old_inputs.sec_80tta_80ttb,
            hra_exemption=to_decimal(summary.old_inputs.hra_exemption + extra_hra),
            other_deductions=to_decimal(summary.old_inputs.other_deductions + extra_other),
        )
        sc_new = DeductionInputs(
            sec_80ccd_2=to_decimal(summary.new_inputs.sec_80ccd_2 + extra_80ccd_2),
        )
        scenario_bundle = replace(base_bundle, deductions=sc_old)
        scenario_comp = compare_regimes_from_bundle(
            scenario_bundle, new_regime_deductions=sc_new
        )
        scenario_old_saving = to_decimal(
            baseline.old_result.final_tax_liability
            - scenario_comp.old_result.final_tax_liability
        )
        scenario_new_saving = to_decimal(
            baseline.new_result.final_tax_liability
            - scenario_comp.new_result.final_tax_liability
        )

    return OptimisationReport(
        financial_year=financial_year,
        baseline=baseline,
        deduction_summary=summary,
        insights=tuple(insights),
        scenario_applied=scenario_applied,
        scenario_comparison=scenario_comp,
        scenario_old_saving=scenario_old_saving,
        scenario_new_saving=scenario_new_saving,
    )
