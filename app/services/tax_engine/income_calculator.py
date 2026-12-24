"""Income head computation and special-rate classification for FY 2025–26.

Computes:
- Salary income with standard deduction (and optional HRA exemption placeholder)
- House property income/loss under Old & New Regime rules
- Income from Other Sources (including family pension deduction & dividend tracking)
- Capital gains classified by asset category + acquisition/sale dates (Sections
  111A, 112, 112A, and 50AA) — NEVER blindly relying on user-selected STCG/LTCG
- Agricultural income tracked separately for partial integration
- Clear warnings / unsupported flags for business receipts & grandfathered assets
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.services.tax_engine.rounding import ZERO, round_paise
from app.services.tax_engine.tax_rules import FinancialYearTaxRules, RegimeRuleSet
from app.services.tax_engine.validators import TaxInputBundle


def _add_months(start: date, months: int) -> date:
    """Add ``months`` calendar months to ``start``, clamping day to month end."""
    month_index = (start.month - 1) + months
    year = start.year + month_index // 12
    month = (month_index % 12) + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(start.day, last_day))


def is_long_term_holding(purchase_date: date, sale_date: date, threshold_months: int) -> bool:
    """Return True if ``sale_date`` is strictly more than ``threshold_months`` after purchase."""
    return sale_date > _add_months(purchase_date, threshold_months)


@dataclass(frozen=True)
class HeadComputationResult:
    """Head-wise taxable income breakdown before Chapter VI-A deductions."""

    gross_salary: Decimal
    standard_deduction_salary: Decimal
    hra_exemption_applied: Decimal
    net_salary: Decimal
    employer_contributions_noted: Decimal

    house_property_raw_total: Decimal
    house_property_taxable: Decimal
    house_property_loss_disallowed: Decimal

    other_sources_slab: Decimal
    dividend_income: Decimal
    family_pension_gross: Decimal
    family_pension_deduction: Decimal
    business_professional_amount: Decimal

    agricultural_income: Decimal

    stcg_111a: Decimal
    ltcg_112a_gross: Decimal
    ltcg_112a_exemption: Decimal
    ltcg_112a_taxable: Decimal
    ltcg_112_taxable: Decimal
    cg_slab_rate: Decimal
    cg_loss_excluded: Decimal

    normal_income_gross: Decimal
    special_rate_income_total: Decimal

    warnings: tuple[str, ...]
    unsupported_flags: tuple[str, ...]


def compute_income_heads(
    bundle: TaxInputBundle,
    rules: FinancialYearTaxRules,
    regime: RegimeRuleSet,
) -> HeadComputationResult:
    """Compute all heads of income for the given taxpayer bundle and regime."""
    warnings: list[str] = []
    unsupported_flags: list[str] = []

    # ------------------------------------------------------------------
    # A. Salary Income
    # ------------------------------------------------------------------
    gross_salary = round_paise(sum((s.gross_salary for s in bundle.salaries), ZERO))
    employer_contrib = round_paise(
        sum((s.employer_contributions for s in bundle.salaries), ZERO)
    )
    std_deduction = round_paise(min(gross_salary, regime.standard_deduction_salary))
    hra_applied = ZERO
    if regime.allows_chapter_vi_a and bundle.deductions.hra_exemption > ZERO:
        hra_applied = round_paise(
            min(bundle.deductions.hra_exemption, max(gross_salary - std_deduction, ZERO))
        )
    net_salary = round_paise(max(gross_salary - std_deduction - hra_applied, ZERO))

    # ------------------------------------------------------------------
    # B. House Property Income
    # ------------------------------------------------------------------
    hp_raw_total = ZERO
    hp_loss_disallowed = ZERO
    for prop in bundle.house_properties:
        share_factor = prop.ownership_share / Decimal("100")
        interest_share = round_paise(prop.home_loan_interest * share_factor)
        if prop.property_usage == "self_occupied":
            if regime.hp_self_occupied_interest_cap > ZERO:
                allowed_interest = min(interest_share, regime.hp_self_occupied_interest_cap)
                hp_income = -allowed_interest
            else:
                hp_income = ZERO
                if interest_share > ZERO:
                    hp_loss_disallowed += interest_share
        else:
            gav = round_paise(prop.gross_annual_rent * share_factor)
            muni_tax = round_paise(prop.municipal_taxes_paid * share_factor)
            nav = round_paise(gav - muni_tax)
            std_30 = round_paise(max(nav, ZERO) * Decimal("0.30"))
            hp_income = round_paise(nav - std_30 - interest_share)

        hp_raw_total += hp_income

    hp_raw_total = round_paise(hp_raw_total)
    if hp_raw_total < ZERO:
        allowed_loss = min(abs(hp_raw_total), regime.hp_loss_interhead_cap)
        if abs(hp_raw_total) > allowed_loss:
            hp_loss_disallowed += abs(hp_raw_total) - allowed_loss
        hp_taxable = -allowed_loss
    else:
        hp_taxable = hp_raw_total

    # ------------------------------------------------------------------
    # C. Other Sources, Business/Professional & Agricultural Income
    # ------------------------------------------------------------------
    other_sources_slab = ZERO
    dividend_income = ZERO
    family_pension_gross = ZERO
    business_prof_total = ZERO
    agricultural_income = ZERO

    for item in bundle.other_incomes:
        amt = round_paise(item.amount)
        if item.category == "dividend":
            dividend_income += amt
        elif item.category == "family_pension":
            family_pension_gross += amt
        elif item.category in ("business", "freelance_professional"):
            business_prof_total += amt
        elif item.category == "agricultural":
            agricultural_income += amt
        else:
            other_sources_slab += amt

    fp_deduction = round_paise(
        min(
            family_pension_gross * regime.family_pension_fraction,
            regime.family_pension_deduction_cap,
        )
    )
    family_pension_net = round_paise(max(family_pension_gross - fp_deduction, ZERO))
    other_sources_slab = round_paise(other_sources_slab + family_pension_net)

    if business_prof_total > ZERO:
        flag = (
            "Business / freelance receipts are included at entered amounts for estimation only; "
            "presumptive taxation (44AD/44ADA), expenses, and depreciation are not yet computed. "
            "Note Section 115BAC(6) restricts frequent switching between regimes for business income."
        )
        unsupported_flags.append(flag)
        warnings.append(flag)

    # ------------------------------------------------------------------
    # D. Capital Gains (determined by asset category + dates)
    # ------------------------------------------------------------------
    stcg_111a = ZERO
    ltcg_112a_gross = ZERO
    ltcg_112 = ZERO
    cg_slab_rate = ZERO
    cg_loss_excluded = ZERO

    for cg in bundle.capital_gains:
        raw_gain = round_paise(cg.sale_value - cg.purchase_value - cg.eligible_expenses)
        if raw_gain < ZERO:
            cg_loss_excluded += abs(raw_gain)
            warnings.append(
                f"Capital loss on '{cg.asset_description or cg.asset_category}' "
                f"is excluded from ordinary income (inter-head set-off not permitted)."
            )
            continue

        if cg.asset_category in ("listed_equity", "equity_mf"):
            is_ltcg = is_long_term_holding(cg.purchase_date, cg.sale_date, 12)
            detected_type = "ltcg" if is_ltcg else "stcg"
            if cg.entered_gain_type != detected_type:
                warnings.append(
                    f"Capital gain '{cg.asset_description or cg.asset_category}' was entered as "
                    f"{cg.entered_gain_type.upper()} but holding dates indicate {detected_type.upper()} "
                    f"(>12 months threshold applied)."
                )
            if is_ltcg:
                ltcg_112a_gross += raw_gain
            else:
                stcg_111a += raw_gain

        elif cg.asset_category == "debt_mf":
            if cg.purchase_date >= rules.debt_mf_50aa_cutoff_date:
                # Section 50AA: deemed STCG at slab rates regardless of holding period.
                cg_slab_rate += raw_gain
                if cg.entered_gain_type == "ltcg":
                    warnings.append(
                        f"Debt MF '{cg.asset_description or 'asset'}' acquired on/after "
                        "1 April 2023 is taxed as STCG at slab rates u/s 50AA."
                    )
            else:
                unsupported_flags.append(
                    f"Pre-1 April 2023 Debt MF '{cg.asset_description or 'asset'}' requires "
                    "grandfathering/transition review and is excluded from automatic tax computation."
                )

        elif cg.asset_category == "property":
            is_ltcg = is_long_term_holding(cg.purchase_date, cg.sale_date, 24)
            if is_ltcg:
                ltcg_112 += raw_gain
                if cg.purchase_date < rules.property_indexation_grandfathered_cutoff:
                    warnings.append(
                        f"Property '{cg.asset_description or 'asset'}' was acquired before "
                        "23 July 2024. Estimated at 12.5% u/s 112 without indexation; verify "
                        "if the optional 20%-with-indexation grandfathering rule gives lower tax."
                    )
            else:
                cg_slab_rate += raw_gain

        elif cg.asset_category == "gold":
            is_ltcg = is_long_term_holding(cg.purchase_date, cg.sale_date, 24)
            if is_ltcg:
                ltcg_112 += raw_gain
            else:
                cg_slab_rate += raw_gain

        else:
            unsupported_flags.append(
                f"Capital gain asset category '{cg.asset_category}' "
                f"('{cg.asset_description or 'asset'}') requires manual tax classification "
                "and is flagged as unsupported."
            )

    ltcg_112a_exemption = round_paise(min(ltcg_112a_gross, rules.ltcg_112a_exemption))
    ltcg_112a_taxable = round_paise(max(ltcg_112a_gross - ltcg_112a_exemption, ZERO))

    normal_income_gross = round_paise(
        max(
            net_salary
            + hp_taxable
            + other_sources_slab
            + dividend_income
            + business_prof_total
            + cg_slab_rate,
            ZERO,
        )
    )
    special_rate_total = round_paise(stcg_111a + ltcg_112a_taxable + ltcg_112)

    return HeadComputationResult(
        gross_salary=gross_salary,
        standard_deduction_salary=std_deduction,
        hra_exemption_applied=hra_applied,
        net_salary=net_salary,
        employer_contributions_noted=employer_contrib,
        house_property_raw_total=hp_raw_total,
        house_property_taxable=hp_taxable,
        house_property_loss_disallowed=round_paise(hp_loss_disallowed),
        other_sources_slab=other_sources_slab,
        dividend_income=round_paise(dividend_income),
        family_pension_gross=round_paise(family_pension_gross),
        family_pension_deduction=fp_deduction,
        business_professional_amount=round_paise(business_prof_total),
        agricultural_income=round_paise(agricultural_income),
        stcg_111a=round_paise(stcg_111a),
        ltcg_112a_gross=round_paise(ltcg_112a_gross),
        ltcg_112a_exemption=ltcg_112a_exemption,
        ltcg_112a_taxable=ltcg_112a_taxable,
        ltcg_112_taxable=round_paise(ltcg_112),
        cg_slab_rate=round_paise(cg_slab_rate),
        cg_loss_excluded=round_paise(cg_loss_excluded),
        normal_income_gross=normal_income_gross,
        special_rate_income_total=special_rate_total,
        warnings=tuple(warnings),
        unsupported_flags=tuple(unsupported_flags),
    )
