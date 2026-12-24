"""Pure validation and taxpayer eligibility helpers for the tax engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Final

from app.services.tax_engine.rounding import ZERO
from app.services.tax_engine.tax_rules import FinancialYearTaxRules

VALID_RESIDENTIAL_STATUSES: Final[tuple[str, ...]] = (
    "resident",
    "rnor",
    "non_resident",
)
VALID_AGE_CATEGORIES: Final[tuple[str, ...]] = ("below_60", "senior", "super_senior")


class TaxValidationError(ValueError):
    """Raised when required inputs for tax calculation are missing or invalid."""


def determine_age_on_fy_end(dob: date, fy_end_date: date) -> int:
    """Compute taxpayer age as on the relevant financial-year end date.

    Aligns with CBDT Circular No. 28/2016: a person born on 1 April attains the
    next age on 31 March of the relevant previous year (e.g. born 1 April 1966
    is treated as 60 for FY 2025–26 / AY 2026–27).
    """
    if dob > fy_end_date:
        raise TaxValidationError("Date of birth cannot be after the end of the financial year.")

    years = fy_end_date.year - dob.year
    # Standard birthday check: if birthday is strictly after Apr 1 of the next year,
    # subtract 1. If birthday is on or before Apr 1 (i.e. (month, day) <= (4, 1)),
    # the person attains ``years`` for that assessment year.
    if (dob.month, dob.day) > (4, 1):
        years -= 1
    return max(years, 0)


def determine_age_category(dob: date | None, fy_end_date: date) -> str | None:
    """Return ``below_60``, ``senior``, ``super_senior``, or ``None`` if DOB missing."""
    if dob is None:
        return None
    age = determine_age_on_fy_end(dob, fy_end_date)
    if age >= 80:
        return "super_senior"
    if age >= 60:
        return "senior"
    return "below_60"


@dataclass(frozen=True)
class TaxpayerProfile:
    """Database-agnostic taxpayer context required by the tax engine."""

    full_name: str
    date_of_birth: date | None
    residential_status: str
    employment_type: str
    financial_year: str

    def validate(self, rules: FinancialYearTaxRules) -> tuple[str, list[str]]:
        """Validate profile completeness and return ``(age_category, warnings)``."""
        warnings: list[str] = []
        if self.residential_status not in VALID_RESIDENTIAL_STATUSES:
            raise TaxValidationError(
                f"Unsupported residential status: '{self.residential_status}'."
            )

        age_category = determine_age_category(self.date_of_birth, rules.fy_end_date)
        if age_category is None:
            warnings.append(
                "Date of birth is missing from your profile. Please update your profile "
                "to confirm senior/super-senior eligibility under the Old Regime."
            )
            age_category = "below_60"

        return age_category, warnings


@dataclass(frozen=True)
class DeductionInputs:
    """Validated deduction interface prepared for Phase 5 integration.

    Defaults strictly to zero when no verified Phase 5 deductions exist.
    """

    sec_80c: Decimal = ZERO
    sec_80d: Decimal = ZERO
    sec_80ccd_1b: Decimal = ZERO
    sec_80ccd_2: Decimal = ZERO
    sec_80e: Decimal = ZERO
    sec_80g: Decimal = ZERO
    sec_80tta_80ttb: Decimal = ZERO
    hra_exemption: Decimal = ZERO
    other_deductions: Decimal = ZERO

    def validate(self) -> None:
        for field_name in (
            "sec_80c",
            "sec_80d",
            "sec_80ccd_1b",
            "sec_80ccd_2",
            "sec_80e",
            "sec_80g",
            "sec_80tta_80ttb",
            "hra_exemption",
            "other_deductions",
        ):
            val = getattr(self, field_name)
            if val < 0:
                raise TaxValidationError(f"Deduction '{field_name}' cannot be negative.")

    @property
    def chapter_vi_a_total(self) -> Decimal:
        return (
            self.sec_80c
            + self.sec_80d
            + self.sec_80ccd_1b
            + self.sec_80e
            + self.sec_80g
            + self.sec_80tta_80ttb
            + self.other_deductions
        )


@dataclass(frozen=True)
class SalaryRecordInput:
    """Pure input snapshot of a salary record."""

    gross_salary: Decimal
    employer_contributions: Decimal = ZERO


@dataclass(frozen=True)
class OtherIncomeRecordInput:
    """Pure input snapshot of an other-income record."""

    category: str
    amount: Decimal
    source_name: str = ""


@dataclass(frozen=True)
class HousePropertyRecordInput:
    """Pure input snapshot of a house-property record."""

    property_usage: str
    ownership_share: Decimal
    gross_annual_rent: Decimal
    municipal_taxes_paid: Decimal
    home_loan_interest: Decimal
    property_description: str = ""


@dataclass(frozen=True)
class CapitalGainRecordInput:
    """Pure input snapshot of a capital-gain disposal record."""

    asset_category: str
    entered_gain_type: str
    purchase_date: date
    sale_date: date
    purchase_value: Decimal
    sale_value: Decimal
    eligible_expenses: Decimal = ZERO
    asset_description: str = ""


@dataclass(frozen=True)
class TaxInputBundle:
    """Complete DB-free input payload passed into the tax engine."""

    profile: TaxpayerProfile
    salaries: tuple[SalaryRecordInput, ...] = field(default_factory=tuple)
    other_incomes: tuple[OtherIncomeRecordInput, ...] = field(default_factory=tuple)
    house_properties: tuple[HousePropertyRecordInput, ...] = field(default_factory=tuple)
    capital_gains: tuple[CapitalGainRecordInput, ...] = field(default_factory=tuple)
    deductions: DeductionInputs = field(default_factory=DeductionInputs)
