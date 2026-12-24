"""Progressive slab-tax calculator operating purely on Decimal."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from app.services.tax_engine.rounding import ZERO, round_paise
from app.services.tax_engine.tax_rules import TaxSlab


@dataclass(frozen=True)
class SlabLineItem:
    """Breakdown of tax computed within a single slab bracket."""

    label: str
    rate: Decimal
    taxable_amount: Decimal
    tax_amount: Decimal


@dataclass(frozen=True)
class SlabTaxResult:
    """Total progressive tax and per-bracket breakdown."""

    total_tax: Decimal
    breakdown: tuple[SlabLineItem, ...]


def calculate_slab_tax(income: Decimal, slabs: tuple[TaxSlab, ...]) -> SlabTaxResult:
    """Compute progressive income tax across ``slabs`` using exact Decimal math."""
    remaining_income = max(Decimal(income), ZERO)
    total_tax = ZERO
    items: list[SlabLineItem] = []

    for slab in slabs:
        if remaining_income <= slab.lower:
            taxable_in_slab = ZERO
        elif slab.upper is None:
            taxable_in_slab = remaining_income - slab.lower
        else:
            taxable_in_slab = min(remaining_income, slab.upper) - slab.lower

        tax_in_slab = round_paise(taxable_in_slab * slab.rate)
        total_tax += tax_in_slab
        items.append(
            SlabLineItem(
                label=slab.label,
                rate=slab.rate,
                taxable_amount=round_paise(taxable_in_slab),
                tax_amount=tax_in_slab,
            )
        )

    return SlabTaxResult(total_tax=round_paise(total_tax), breakdown=tuple(items))


def get_basic_exemption_limit(slabs: tuple[TaxSlab, ...]) -> Decimal:
    """Return the upper bound of the 0% slab bracket."""
    for slab in slabs:
        if slab.rate == 0 and slab.upper is not None:
            return slab.upper
    return ZERO
