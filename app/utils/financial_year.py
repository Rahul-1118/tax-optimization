"""Indian financial-year management and exact INR currency formatting helpers.

Keeps Financial Year (FY) strictly distinct from Assessment Year (AY) and
provides a single extensible registry so future financial years can be added
without rewriting income or tax modules.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Final


@dataclass(frozen=True)
class FinancialYearOption:
    """Mapping between an Indian Financial Year (FY) and Assessment Year (AY)."""

    code: str  # Canonical DB key, e.g. "2025-26"
    fy_label: str  # Display label, e.g. "FY 2025–26"
    ay_label: str  # Display label, e.g. "AY 2026–27"
    start_year: int
    end_year: int


DEFAULT_FINANCIAL_YEAR: Final[str] = "2025-26"

SUPPORTED_FINANCIAL_YEARS: Final[tuple[FinancialYearOption, ...]] = (
    FinancialYearOption(
        code="2024-25",
        fy_label="FY 2024–25",
        ay_label="AY 2025–26",
        start_year=2024,
        end_year=2025,
    ),
    FinancialYearOption(
        code="2025-26",
        fy_label="FY 2025–26",
        ay_label="AY 2026–27",
        start_year=2025,
        end_year=2026,
    ),
    FinancialYearOption(
        code="2026-27",
        fy_label="FY 2026–27",
        ay_label="AY 2027–28",
        start_year=2026,
        end_year=2027,
    ),
    FinancialYearOption(
        code="2027-28",
        fy_label="FY 2027–28",
        ay_label="AY 2028–29",
        start_year=2027,
        end_year=2028,
    ),
)

_FY_MAP: Final[dict[str, FinancialYearOption]] = {
    opt.code: opt for opt in SUPPORTED_FINANCIAL_YEARS
}

ZERO_MONEY: Final[Decimal] = Decimal("0.00")


def is_valid_fy(code: str | None) -> bool:
    """Return True if ``code`` matches a registered financial year."""
    return bool(code and code.strip() in _FY_MAP)


def get_fy_option(code: str | None) -> FinancialYearOption:
    """Return the option matching ``code``, falling back to ``DEFAULT_FINANCIAL_YEAR``."""
    if code and code.strip() in _FY_MAP:
        return _FY_MAP[code.strip()]
    return _FY_MAP[DEFAULT_FINANCIAL_YEAR]


def format_fy_label(code: str | None) -> str:
    """Return the formatted Financial Year label (e.g. ``FY 2025–26``)."""
    return get_fy_option(code).fy_label


def format_ay_label(code: str | None) -> str:
    """Return the corresponding Assessment Year label (e.g. ``AY 2026–27``)."""
    return get_fy_option(code).ay_label


def get_assessment_year(code: str | None) -> str:
    """Return the AY code (e.g. ``2026-27``) for a given FY code."""
    opt = get_fy_option(code)
    return f"{opt.end_year}-{str(opt.end_year + 1)[-2:]}"


def get_fy_choices() -> list[tuple[str, str]]:
    """Return select-field ``(value, label)`` pairs for supported financial years."""
    return [(opt.code, f"{opt.fy_label} ({opt.ay_label})") for opt in SUPPORTED_FINANCIAL_YEARS]


def to_decimal(value: Decimal | int | float | str | None) -> Decimal:
    """Safely convert a numeric value into a 2-decimal-place ``Decimal``."""
    if value is None or value == "":
        return ZERO_MONEY
    if isinstance(value, Decimal):
        return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError):
        return ZERO_MONEY


def format_inr(value: Decimal | int | float | str | None, show_decimals: bool = True) -> str:
    """Format a monetary amount using the Indian numbering system (e.g. ``₹12,34,567.00``)."""
    amount = to_decimal(value)
    sign = "-" if amount < 0 else ""
    abs_amount = abs(amount)
    formatted = f"{abs_amount:.2f}"
    integer_part, decimal_part = formatted.split(".")

    if len(integer_part) > 3:
        last_three = integer_part[-3:]
        remaining = integer_part[:-3]
        groups: list[str] = []
        while len(remaining) > 2:
            groups.insert(0, remaining[-2:])
            remaining = remaining[:-2]
        if remaining:
            groups.insert(0, remaining)
        grouped = f"{','.join(groups)},{last_three}"
    else:
        grouped = integer_part

    if show_decimals:
        return f"{sign}₹{grouped}.{decimal_part}"
    return f"{sign}₹{grouped}"
