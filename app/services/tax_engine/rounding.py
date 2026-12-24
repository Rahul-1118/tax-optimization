"""Statutory rounding utilities under the Income-tax Act, 1961.

All functions operate strictly on Python ``Decimal`` values using
``ROUND_HALF_UP`` to avoid IEEE-754 floating-point errors.
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

ZERO = Decimal("0.00")
TEN = Decimal("10")


def round_paise(amount: Decimal) -> Decimal:
    """Round a Decimal to 2 decimal places (paise) using half-up rounding."""
    return Decimal(amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def round_rupee(amount: Decimal) -> Decimal:
    """Round a Decimal to the nearest whole rupee using half-up rounding."""
    return Decimal(amount).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def round_to_nearest_ten(amount: Decimal) -> Decimal:
    """Round to the nearest multiple of ₹10 (Sections 288A and 288B).

    Under Sections 288A (total income) and 288B (tax payable / refundable),
    any fraction of a rupee is ignored first, then if the last digit is 5 or
    more it is rounded up to the next multiple of 10; otherwise down.
    """
    value = Decimal(amount)
    if value <= 0:
        return Decimal("0")
    whole = value.to_integral_value(rounding="ROUND_DOWN")
    remainder = whole % TEN
    if remainder >= Decimal("5"):
        return whole + (TEN - remainder)
    return whole - remainder
