"""Health and Education Cess calculator (4% on tax + surcharge)."""

from __future__ import annotations

from decimal import Decimal

from app.services.tax_engine.rounding import ZERO, round_paise


def calculate_cess(tax_plus_surcharge: Decimal, cess_rate: Decimal) -> Decimal:
    """Compute Health and Education Cess on ``tax_plus_surcharge``."""
    base = max(Decimal(tax_plus_surcharge), ZERO)
    return round_paise(base * Decimal(cess_rate))
