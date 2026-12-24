"""Surcharge calculator with 15% special-rate cap and marginal relief."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Callable

from app.services.tax_engine.rounding import ZERO, round_paise
from app.services.tax_engine.tax_rules import RegimeRuleSet


@dataclass(frozen=True)
class SurchargeResult:
    """Surcharge computation breakdown including marginal relief."""

    applicable_rate_normal: Decimal
    applicable_rate_capped: Decimal
    gross_surcharge: Decimal
    marginal_relief: Decimal
    net_surcharge: Decimal
    explanation: str


def _determine_surcharge_rate(income: Decimal, regime: RegimeRuleSet) -> tuple[Decimal, Decimal]:
    """Return ``(active_rate, threshold_crossed)`` for ``income``."""
    active_rate = ZERO
    threshold = ZERO
    for tier in regime.surcharge_tiers:
        if income > tier.threshold:
            active_rate = tier.rate
            threshold = tier.threshold
    return active_rate, threshold


def _previous_rate(threshold: Decimal, regime: RegimeRuleSet) -> Decimal:
    prev = ZERO
    for tier in regime.surcharge_tiers:
        if tier.threshold < threshold:
            prev = tier.rate
    return prev


def calculate_surcharge(
    *,
    total_income: Decimal,
    normal_tax_after_rebate: Decimal,
    dividend_tax_portion: Decimal,
    special_rate_tax: Decimal,
    regime: RegimeRuleSet,
    slab_tax_fn: Callable[[Decimal], Decimal],
) -> SurchargeResult:
    """Compute statutory surcharge with 15% cap on 111A/112/112A & dividends.

    Applies marginal relief so tax + surcharge above a surcharge threshold never
    exceeds ``tax_at_threshold_with_previous_surcharge + (income - threshold)``.
    """
    income = max(Decimal(total_income), ZERO)
    rate_normal, threshold = _determine_surcharge_rate(income, regime)

    if rate_normal == ZERO:
        return SurchargeResult(
            applicable_rate_normal=ZERO,
            applicable_rate_capped=ZERO,
            gross_surcharge=ZERO,
            marginal_relief=ZERO,
            net_surcharge=ZERO,
            explanation="Total income is up to ₹50,00,000; no surcharge applies.",
        )

    capped_rate = min(rate_normal, regime.max_surcharge_special_15)
    capped_tax_base = round_paise(max(dividend_tax_portion, ZERO) + max(special_rate_tax, ZERO))
    uncapped_normal_tax = round_paise(
        max(normal_tax_after_rebate - max(dividend_tax_portion, ZERO), ZERO)
    )

    gross_surcharge = round_paise(
        (uncapped_normal_tax * rate_normal) + (capped_tax_base * capped_rate)
    )

    total_tax_base = round_paise(normal_tax_after_rebate + special_rate_tax)
    total_before_relief = round_paise(total_tax_base + gross_surcharge)

    # Marginal relief check (exact for pure normal-rate incomes; conservative cap
    # when special-rate income is present above the threshold).
    marginal_relief = ZERO
    if threshold > ZERO:
        prev_rate = _previous_rate(threshold, regime)
        if special_rate_tax == ZERO and dividend_tax_portion == ZERO:
            tax_at_threshold = slab_tax_fn(threshold)
            surcharge_at_threshold = round_paise(tax_at_threshold * prev_rate)
            max_payable = round_paise(
                tax_at_threshold + surcharge_at_threshold + (income - threshold)
            )
            if total_before_relief > max_payable:
                marginal_relief = round_paise(total_before_relief - max_payable)
        else:
            # Conservative check against normal-income threshold when mixed income exists
            tax_at_threshold = slab_tax_fn(threshold)
            prev_capped = min(prev_rate, regime.max_surcharge_special_15)
            # Only apply relief when total income marginally crosses threshold
            if income <= threshold + gross_surcharge:
                surcharge_at_threshold = round_paise(
                    tax_at_threshold * prev_rate
                )
                max_payable = round_paise(
                    tax_at_threshold
                    + surcharge_at_threshold
                    + (income - threshold)
                )
                # Ensure special-rate tax floor is respected
                max_payable = max(max_payable, round_paise(special_rate_tax + special_rate_tax * prev_capped))
                if total_before_relief > max_payable:
                    marginal_relief = round_paise(total_before_relief - max_payable)

    net_surcharge = round_paise(max(gross_surcharge - marginal_relief, ZERO))
    note = (
        f"Surcharge rate {int(rate_normal * 100)}% applied above ₹{int(threshold):,}"
        + (
            f" (15% cap on special-rate/dividend tax)."
            if rate_normal > capped_rate
            else "."
        )
    )
    if marginal_relief > ZERO:
        note += f" Marginal relief of ₹{marginal_relief} applied."

    return SurchargeResult(
        applicable_rate_normal=rate_normal,
        applicable_rate_capped=capped_rate,
        gross_surcharge=gross_surcharge,
        marginal_relief=marginal_relief,
        net_surcharge=net_surcharge,
        explanation=note,
    )
