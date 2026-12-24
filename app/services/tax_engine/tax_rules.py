"""Centralised statutory tax rules configuration for FY 2025–26 (AY 2026–27).

Every slab, threshold, deduction limit, surcharge tier, and special rate is
sourced from the Income-tax Act, 1961 as amended by the Finance Act, 2025.
See ``TAX_RULES_FY_2025_26.md`` for official source URLs and verification notes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final


@dataclass(frozen=True)
class TaxSlab:
    """One progressive tax bracket: ``(lower_exclusive, upper_inclusive, rate)``.

    ``upper=None`` represents an unbounded top bracket.
    """

    lower: Decimal
    upper: Decimal | None
    rate: Decimal
    label: str


@dataclass(frozen=True)
class SurchargeTier:
    """Surcharge tier applied when total income exceeds ``threshold``."""

    threshold: Decimal
    rate: Decimal
    label: str


@dataclass(frozen=True)
class RegimeRuleSet:
    """Complete statutory parameters for a single tax regime."""

    name: str
    standard_deduction_salary: Decimal
    family_pension_deduction_cap: Decimal
    family_pension_fraction: Decimal
    slabs_by_age: dict[str, tuple[TaxSlab, ...]]
    rebate_87a_threshold: Decimal
    rebate_87a_max: Decimal
    rebate_87a_marginal_relief: bool
    surcharge_tiers: tuple[SurchargeTier, ...]
    max_surcharge_normal: Decimal
    max_surcharge_special_15: Decimal
    hp_self_occupied_interest_cap: Decimal
    hp_loss_interhead_cap: Decimal
    allows_chapter_vi_a: bool
    allows_80ccd_2: bool


@dataclass(frozen=True)
class FinancialYearTaxRules:
    """Immutable tax-rule bundle for a single Indian financial year."""

    financial_year: str
    assessment_year: str
    rules_version: str
    fy_start_date: date
    fy_end_date: date
    effective_source: str
    verification_date: str
    cess_rate: Decimal
    ltcg_112a_exemption: Decimal
    stcg_111a_rate: Decimal
    ltcg_112a_rate: Decimal
    ltcg_112_rate: Decimal
    agri_partial_integration_threshold: Decimal
    debt_mf_50aa_cutoff_date: date
    property_indexation_grandfathered_cutoff: date
    new_regime: RegimeRuleSet
    old_regime: RegimeRuleSet


def _d(value: str | int) -> Decimal:
    return Decimal(str(value))


NEW_REGIME_SLABS_FY2526: Final[tuple[TaxSlab, ...]] = (
    TaxSlab(_d(0), _d(400_000), _d("0.00"), "Up to ₹4,00,000"),
    TaxSlab(_d(400_000), _d(800_000), _d("0.05"), "₹4,00,001 – ₹8,00,000"),
    TaxSlab(_d(800_000), _d(1_200_000), _d("0.10"), "₹8,00,001 – ₹12,00,000"),
    TaxSlab(_d(1_200_000), _d(1_600_000), _d("0.15"), "₹12,00,001 – ₹16,00,000"),
    TaxSlab(_d(1_600_000), _d(2_000_000), _d("0.20"), "₹16,00,001 – ₹20,00,000"),
    TaxSlab(_d(2_000_000), _d(2_400_000), _d("0.25"), "₹20,00,001 – ₹24,00,000"),
    TaxSlab(_d(2_400_000), None, _d("0.30"), "Above ₹24,00,000"),
)

OLD_SLABS_BELOW_60: Final[tuple[TaxSlab, ...]] = (
    TaxSlab(_d(0), _d(250_000), _d("0.00"), "Up to ₹2,50,000"),
    TaxSlab(_d(250_000), _d(500_000), _d("0.05"), "₹2,50,001 – ₹5,00,000"),
    TaxSlab(_d(500_000), _d(1_000_000), _d("0.20"), "₹5,00,001 – ₹10,00,000"),
    TaxSlab(_d(1_000_000), None, _d("0.30"), "Above ₹10,00,000"),
)

OLD_SLABS_SENIOR: Final[tuple[TaxSlab, ...]] = (
    TaxSlab(_d(0), _d(300_000), _d("0.00"), "Up to ₹3,00,000"),
    TaxSlab(_d(300_000), _d(500_000), _d("0.05"), "₹3,00,001 – ₹5,00,000"),
    TaxSlab(_d(500_000), _d(1_000_000), _d("0.20"), "₹5,00,001 – ₹10,00,000"),
    TaxSlab(_d(1_000_000), None, _d("0.30"), "Above ₹10,00,000"),
)

OLD_SLABS_SUPER_SENIOR: Final[tuple[TaxSlab, ...]] = (
    TaxSlab(_d(0), _d(500_000), _d("0.00"), "Up to ₹5,00,000"),
    TaxSlab(_d(500_000), _d(1_000_000), _d("0.20"), "₹5,00,001 – ₹10,00,000"),
    TaxSlab(_d(1_000_000), None, _d("0.30"), "Above ₹10,00,000"),
)

FY_2025_26_RULES: Final[FinancialYearTaxRules] = FinancialYearTaxRules(
    financial_year="2025-26",
    assessment_year="2026-27",
    rules_version="FY2025-26-FA2025-v1.0",
    fy_start_date=date(2025, 4, 1),
    fy_end_date=date(2026, 3, 31),
    effective_source="Income-tax Act, 1961 as amended by Finance Act, 2025",
    verification_date="2026-12-23",
    cess_rate=_d("0.04"),
    ltcg_112a_exemption=_d(125_000),
    stcg_111a_rate=_d("0.20"),
    ltcg_112a_rate=_d("0.125"),
    ltcg_112_rate=_d("0.125"),
    agri_partial_integration_threshold=_d(5_000),
    debt_mf_50aa_cutoff_date=date(2023, 4, 1),
    property_indexation_grandfathered_cutoff=date(2024, 7, 23),
    new_regime=RegimeRuleSet(
        name="new",
        standard_deduction_salary=_d(75_000),
        family_pension_deduction_cap=_d(25_000),
        family_pension_fraction=_d("1") / _d("3"),
        slabs_by_age={
            "below_60": NEW_REGIME_SLABS_FY2526,
            "senior": NEW_REGIME_SLABS_FY2526,
            "super_senior": NEW_REGIME_SLABS_FY2526,
        },
        rebate_87a_threshold=_d(1_200_000),
        rebate_87a_max=_d(60_000),
        rebate_87a_marginal_relief=True,
        surcharge_tiers=(
            SurchargeTier(_d(5_000_000), _d("0.10"), "10% (Income > ₹50L – ₹1Cr)"),
            SurchargeTier(_d(10_000_000), _d("0.15"), "15% (Income > ₹1Cr – ₹2Cr)"),
            SurchargeTier(_d(20_000_000), _d("0.25"), "25% (Income > ₹2Cr, capped)"),
        ),
        max_surcharge_normal=_d("0.25"),
        max_surcharge_special_15=_d("0.15"),
        hp_self_occupied_interest_cap=_d(0),
        hp_loss_interhead_cap=_d(0),
        allows_chapter_vi_a=False,
        allows_80ccd_2=True,
    ),
    old_regime=RegimeRuleSet(
        name="old",
        standard_deduction_salary=_d(50_000),
        family_pension_deduction_cap=_d(15_000),
        family_pension_fraction=_d("1") / _d("3"),
        slabs_by_age={
            "below_60": OLD_SLABS_BELOW_60,
            "senior": OLD_SLABS_SENIOR,
            "super_senior": OLD_SLABS_SUPER_SENIOR,
        },
        rebate_87a_threshold=_d(500_000),
        rebate_87a_max=_d(12_500),
        rebate_87a_marginal_relief=False,
        surcharge_tiers=(
            SurchargeTier(_d(5_000_000), _d("0.10"), "10% (Income > ₹50L – ₹1Cr)"),
            SurchargeTier(_d(10_000_000), _d("0.15"), "15% (Income > ₹1Cr – ₹2Cr)"),
            SurchargeTier(_d(20_000_000), _d("0.25"), "25% (Income > ₹2Cr – ₹5Cr)"),
            SurchargeTier(_d(50_000_000), _d("0.37"), "37% (Income > ₹5Cr)"),
        ),
        max_surcharge_normal=_d("0.37"),
        max_surcharge_special_15=_d("0.15"),
        hp_self_occupied_interest_cap=_d(200_000),
        hp_loss_interhead_cap=_d(200_000),
        allows_chapter_vi_a=True,
        allows_80ccd_2=True,
    ),
)

TAX_RULES_REGISTRY: Final[dict[str, FinancialYearTaxRules]] = {
    "2025-26": FY_2025_26_RULES,
}


class UnsupportedFinancialYearError(ValueError):
    """Raised when tax rules are requested for an unsupported financial year."""


def get_tax_rules(financial_year: str) -> FinancialYearTaxRules:
    """Return statutory tax rules for ``financial_year`` or raise a clear error."""
    code = (financial_year or "").strip()
    rules = TAX_RULES_REGISTRY.get(code)
    if rules is None:
        supported = ", ".join(sorted(TAX_RULES_REGISTRY))
        raise UnsupportedFinancialYearError(
            f"Tax calculation rules for FY '{code}' are not implemented yet. "
            f"Currently supported: {supported}."
        )
    return rules
