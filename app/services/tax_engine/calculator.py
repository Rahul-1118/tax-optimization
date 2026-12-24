"""Main orchestrator for the 16-step Indian Income Tax Calculation Engine."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from app.services.tax_engine.cess_calculator import calculate_cess
from app.services.tax_engine.income_calculator import (
    HeadComputationResult,
    compute_income_heads,
)
from app.services.tax_engine.rebate_calculator import RebateResult, calculate_rebate_87a
from app.services.tax_engine.rounding import ZERO, round_paise, round_to_nearest_ten
from app.services.tax_engine.slab_calculator import (
    SlabLineItem,
    calculate_slab_tax,
    get_basic_exemption_limit,
)
from app.services.tax_engine.surcharge_calculator import (
    SurchargeResult,
    calculate_surcharge,
)
from app.services.tax_engine.tax_rules import (
    FinancialYearTaxRules,
    RegimeRuleSet,
    get_tax_rules,
)
from app.services.tax_engine.validators import TaxInputBundle


@dataclass(frozen=True)
class RegimeTaxResult:
    """Complete auditable breakdown for one tax regime calculation."""

    regime: str
    financial_year: str
    assessment_year: str
    rules_version: str
    age_category: str
    residential_status: str

    heads: HeadComputationResult
    chapter_vi_a_deductions_allowed: Decimal
    sec_80ccd_2_allowed: Decimal
    total_deductions_applied: Decimal

    normal_taxable_income: Decimal
    special_rate_taxable_income: Decimal
    total_taxable_income_unrounded: Decimal
    total_taxable_income: Decimal  # Section 288A rounded to nearest ₹10

    slab_breakdown: tuple[SlabLineItem, ...]
    normal_slab_tax: Decimal
    agricultural_partial_integration_applied: bool

    stcg_111a_tax: Decimal
    ltcg_112a_tax: Decimal
    ltcg_112_tax: Decimal
    special_rate_tax_total: Decimal

    tax_before_rebate: Decimal
    rebate: RebateResult
    tax_after_rebate: Decimal
    surcharge: SurchargeResult
    cess: Decimal
    tax_unrounded: Decimal
    final_tax_liability: Decimal  # Section 288B rounded to nearest ₹10

    warnings: tuple[str, ...]
    unsupported_flags: tuple[str, ...]


def calculate_regime_tax(
    bundle: TaxInputBundle,
    regime_name: str,
    rules: FinancialYearTaxRules | None = None,
) -> RegimeTaxResult:
    """Run the full 16-step tax calculation sequence for ``old`` or ``new`` regime."""
    active_rules = rules or get_tax_rules(bundle.profile.financial_year)
    if regime_name not in ("old", "new"):
        raise ValueError(f"Unsupported tax regime '{regime_name}'. Use 'old' or 'new'.")

    regime: RegimeRuleSet = (
        active_rules.new_regime if regime_name == "new" else active_rules.old_regime
    )

    # Step 1 & 2: Validate taxpayer profile & deduction inputs
    age_category, profile_warnings = bundle.profile.validate(active_rules)
    bundle.deductions.validate()

    # Step 3–6: Compute income heads, exemptions, and standard deduction
    heads = compute_income_heads(bundle, active_rules, regime)
    warnings = list(profile_warnings) + list(heads.warnings)
    unsupported = list(heads.unsupported_flags)

    # Step 7–8: Apply eligible Chapter VI-A & Section 80CCD(2) deductions
    sec_80ccd_2 = round_paise(bundle.deductions.sec_80ccd_2) if regime.allows_80ccd_2 else ZERO
    chapter_vi_a = (
        round_paise(bundle.deductions.chapter_vi_a_total)
        if regime.allows_chapter_vi_a
        else ZERO
    )
    requested_deductions = round_paise(sec_80ccd_2 + chapter_vi_a)
    # Deductions cannot reduce normal income below zero or apply to special-rate CG
    total_deductions = round_paise(min(requested_deductions, heads.normal_income_gross))

    # Step 9: Total taxable income (Section 288A rounding)
    normal_taxable = round_paise(max(heads.normal_income_gross - total_deductions, ZERO))
    special_taxable = heads.special_rate_income_total
    total_unrounded = round_paise(normal_taxable + special_taxable)
    total_rounded = round_to_nearest_ten(total_unrounded)

    # Preserve rounding adjustment on normal taxable income where possible
    normal_for_tax = max(total_rounded - special_taxable, ZERO)

    slabs = regime.slabs_by_age[age_category]
    basic_exemption = get_basic_exemption_limit(slabs)

    # Step 10: Ordinary slab-rate tax (with agricultural partial integration when applicable)
    agri_applied = False
    if (
        heads.agricultural_income > active_rules.agri_partial_integration_threshold
        and normal_for_tax > basic_exemption
    ):
        agri_applied = True
        combined_slab = calculate_slab_tax(normal_for_tax + heads.agricultural_income, slabs)
        exempt_plus_agri = calculate_slab_tax(basic_exemption + heads.agricultural_income, slabs)
        normal_slab_tax = round_paise(max(combined_slab.total_tax - exempt_plus_agri.total_tax, ZERO))
        slab_breakdown = combined_slab.breakdown
    else:
        slab_res = calculate_slab_tax(normal_for_tax, slabs)
        normal_slab_tax = slab_res.total_tax
        slab_breakdown = slab_res.breakdown

    # Step 11: Special-rate capital gains tax (calculated strictly separately)
    stcg_111a_tax = round_paise(heads.stcg_111a * active_rules.stcg_111a_rate)
    ltcg_112a_tax = round_paise(heads.ltcg_112a_taxable * active_rules.ltcg_112a_rate)
    ltcg_112_tax = round_paise(heads.ltcg_112_taxable * active_rules.ltcg_112_rate)
    special_rate_tax = round_paise(stcg_111a_tax + ltcg_112a_tax + ltcg_112_tax)

    tax_before_rebate = round_paise(normal_slab_tax + special_rate_tax)

    # Step 12: Section 87A rebate (strictly on normal slab tax — NEVER on special-rate CG)
    rebate = calculate_rebate_87a(
        residential_status=bundle.profile.residential_status,
        normal_taxable_income=total_rounded,
        normal_slab_tax=normal_slab_tax,
        regime=regime,
    )
    tax_after_rebate = round_paise(rebate.normal_tax_after_rebate + special_rate_tax)

    # Approximate proportional dividend tax share for the 15% surcharge cap
    dividend_tax_portion = ZERO
    if heads.dividend_income > ZERO and normal_for_tax > ZERO and rebate.normal_tax_after_rebate > ZERO:
        ratio = min(heads.dividend_income / normal_for_tax, Decimal("1"))
        dividend_tax_portion = round_paise(rebate.normal_tax_after_rebate * ratio)

    # Step 13: Surcharge & marginal relief
    surcharge = calculate_surcharge(
        total_income=total_rounded,
        normal_tax_after_rebate=rebate.normal_tax_after_rebate,
        dividend_tax_portion=dividend_tax_portion,
        special_rate_tax=special_rate_tax,
        regime=regime,
        slab_tax_fn=lambda amt: calculate_slab_tax(amt, slabs).total_tax,
    )

    # Step 14: Health & Education Cess (4% on tax + surcharge)
    cess = calculate_cess(tax_after_rebate + surcharge.net_surcharge, active_rules.cess_rate)

    # Step 15 & 16: Final tax liability (Section 288B rounding to nearest ₹10)
    tax_unrounded = round_paise(tax_after_rebate + surcharge.net_surcharge + cess)
    final_tax = round_to_nearest_ten(tax_unrounded)

    return RegimeTaxResult(
        regime=regime_name,
        financial_year=active_rules.financial_year,
        assessment_year=active_rules.assessment_year,
        rules_version=active_rules.rules_version,
        age_category=age_category,
        residential_status=bundle.profile.residential_status,
        heads=heads,
        chapter_vi_a_deductions_allowed=chapter_vi_a,
        sec_80ccd_2_allowed=sec_80ccd_2,
        total_deductions_applied=total_deductions,
        normal_taxable_income=normal_for_tax,
        special_rate_taxable_income=special_taxable,
        total_taxable_income_unrounded=total_unrounded,
        total_taxable_income=total_rounded,
        slab_breakdown=slab_breakdown,
        normal_slab_tax=normal_slab_tax,
        agricultural_partial_integration_applied=agri_applied,
        stcg_111a_tax=stcg_111a_tax,
        ltcg_112a_tax=ltcg_112a_tax,
        ltcg_112_tax=ltcg_112_tax,
        special_rate_tax_total=special_rate_tax,
        tax_before_rebate=tax_before_rebate,
        rebate=rebate,
        tax_after_rebate=tax_after_rebate,
        surcharge=surcharge,
        cess=cess,
        tax_unrounded=tax_unrounded,
        final_tax_liability=final_tax,
        warnings=tuple(dict.fromkeys(warnings)),
        unsupported_flags=tuple(dict.fromkeys(unsupported)),
    )
