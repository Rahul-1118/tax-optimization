"""Section 87A rebate and statutory marginal relief calculator."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from app.services.tax_engine.rounding import ZERO, round_paise
from app.services.tax_engine.tax_rules import RegimeRuleSet


@dataclass(frozen=True)
class RebateResult:
    """Section 87A rebate and marginal relief outcome."""

    eligible: bool
    rebate_amount: Decimal
    marginal_relief: Decimal
    total_relief: Decimal
    normal_tax_after_rebate: Decimal
    explanation: str


def calculate_rebate_87a(
    *,
    residential_status: str,
    normal_taxable_income: Decimal,
    normal_slab_tax: Decimal,
    regime: RegimeRuleSet,
) -> RebateResult:
    """Compute Section 87A rebate strictly on normal slab-rate tax.

    Special-rate capital gains tax (u/s 111A, 112, 112A) is NEVER passed into
    this function so rebate cannot be improperly applied to special-rate tax.
    """
    tax = max(Decimal(normal_slab_tax), ZERO)
    income = max(Decimal(normal_taxable_income), ZERO)

    if residential_status not in ("resident", "rnor"):
        return RebateResult(
            eligible=False,
            rebate_amount=ZERO,
            marginal_relief=ZERO,
            total_relief=ZERO,
            normal_tax_after_rebate=round_paise(tax),
            explanation="Section 87A rebate is available only to resident individuals.",
        )

    if income <= regime.rebate_87a_threshold:
        rebate = round_paise(min(tax, regime.rebate_87a_max))
        return RebateResult(
            eligible=True,
            rebate_amount=rebate,
            marginal_relief=ZERO,
            total_relief=rebate,
            normal_tax_after_rebate=round_paise(max(tax - rebate, ZERO)),
            explanation=(
                f"Income is within the ₹{int(regime.rebate_87a_threshold):,} threshold; "
                f"rebate up to ₹{int(regime.rebate_87a_max):,} applied on normal slab tax."
            ),
        )

    # Above threshold: check Section 87A marginal relief (New Tax Regime only).
    if regime.rebate_87a_marginal_relief:
        excess_over_threshold = round_paise(income - regime.rebate_87a_threshold)
        if tax > excess_over_threshold:
            marginal_relief = round_paise(tax - excess_over_threshold)
            return RebateResult(
                eligible=True,
                rebate_amount=ZERO,
                marginal_relief=marginal_relief,
                total_relief=marginal_relief,
                normal_tax_after_rebate=round_paise(excess_over_threshold),
                explanation=(
                    "Marginal relief u/s 87A limits normal tax to the income exceeding "
                    f"₹{int(regime.rebate_87a_threshold):,}."
                ),
            )

    return RebateResult(
        eligible=False,
        rebate_amount=ZERO,
        marginal_relief=ZERO,
        total_relief=ZERO,
        normal_tax_after_rebate=round_paise(tax),
        explanation=(
            f"Normal income exceeds the ₹{int(regime.rebate_87a_threshold):,} threshold; "
            "no Section 87A rebate applies."
        ),
    )
