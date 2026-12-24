"""Database models for taxpayer income management (Phase 3).

All monetary values use SQLAlchemy ``Numeric(14, 2)`` paired with Python
``Decimal`` to prevent floating-point rounding drift. No final tax liabilities,
exemptions, or special-rate calculations are computed here — those belong to
the Phase 4 tax calculation engine.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Final

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db
from app.utils.financial_year import DEFAULT_FINANCIAL_YEAR, to_decimal


def _utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Enumerated choices (single source of truth for DB checks, forms, templates)
# ---------------------------------------------------------------------------

SALARY_FREQUENCY_CHOICES: Final[list[tuple[str, str]]] = [
    ("annual", "Annual"),
    ("monthly", "Monthly"),
    ("quarterly", "Quarterly"),
    ("custom", "Custom / Partial Year"),
]

OTHER_INCOME_CATEGORY_CHOICES: Final[list[tuple[str, str]]] = [
    ("savings_interest", "Interest — Savings Account"),
    ("fd_interest", "Interest — Fixed Deposit"),
    ("rd_interest", "Interest — Recurring Deposit"),
    ("other_interest", "Interest — Other"),
    ("dividend", "Dividend Income"),
    ("family_pension", "Family Pension"),
    ("freelance_professional", "Freelance / Professional Income"),
    ("business", "Business Income"),
    ("agricultural", "Agricultural Income"),
    ("other", "Other Income"),
]

PROPERTY_TYPE_CHOICES: Final[list[tuple[str, str]]] = [
    ("residential", "Residential"),
    ("commercial", "Commercial"),
    ("mixed", "Mixed Use"),
    ("other", "Other"),
]

PROPERTY_USAGE_CHOICES: Final[list[tuple[str, str]]] = [
    ("self_occupied", "Self-Occupied"),
    ("let_out", "Let-Out"),
    ("deemed_let_out", "Deemed Let-Out"),
]

CAPITAL_GAIN_TYPE_CHOICES: Final[list[tuple[str, str]]] = [
    ("stcg", "Short-Term Capital Gains (STCG)"),
    ("ltcg", "Long-Term Capital Gains (LTCG)"),
]

ASSET_CATEGORY_CHOICES: Final[list[tuple[str, str]]] = [
    ("listed_equity", "Listed Equity Shares"),
    ("equity_mf", "Equity Mutual Funds"),
    ("debt_mf", "Debt Mutual Funds"),
    ("property", "Property / Real Estate"),
    ("gold", "Gold / Precious Metals"),
    ("other", "Other Assets"),
]

_SALARY_FREQ_LABELS = dict(SALARY_FREQUENCY_CHOICES)
_OTHER_CAT_LABELS = dict(OTHER_INCOME_CATEGORY_CHOICES)
_PROP_TYPE_LABELS = dict(PROPERTY_TYPE_CHOICES)
_PROP_USAGE_LABELS = dict(PROPERTY_USAGE_CHOICES)
_CG_TYPE_LABELS = dict(CAPITAL_GAIN_TYPE_CHOICES)
_ASSET_CAT_LABELS = dict(ASSET_CATEGORY_CHOICES)


# ---------------------------------------------------------------------------
# 1. Salary Income
# ---------------------------------------------------------------------------


class SalaryIncome(db.Model):
    """Gross salary income components entered by a salaried taxpayer.

    Employer contributions are stored separately from gross salary components
    to prevent double-counting and to preserve exact data for Phase 4 tax rules.
    """

    __tablename__ = "salary_incomes"
    __table_args__ = (
        CheckConstraint(
            "salary_frequency IN ('annual', 'monthly', 'quarterly', 'custom')",
            name="ck_salary_frequency",
        ),
        CheckConstraint("basic_salary >= 0", name="ck_salary_basic_non_neg"),
        CheckConstraint("dearness_allowance >= 0", name="ck_salary_da_non_neg"),
        CheckConstraint("hra >= 0", name="ck_salary_hra_non_neg"),
        CheckConstraint("special_allowance >= 0", name="ck_salary_special_non_neg"),
        CheckConstraint("other_allowances >= 0", name="ck_salary_other_allow_non_neg"),
        CheckConstraint("bonus >= 0", name="ck_salary_bonus_non_neg"),
        CheckConstraint("commission >= 0", name="ck_salary_commission_non_neg"),
        CheckConstraint("perquisites >= 0", name="ck_salary_perquisites_non_neg"),
        CheckConstraint(
            "other_salary_components >= 0", name="ck_salary_other_comp_non_neg"
        ),
        CheckConstraint(
            "employer_contributions >= 0", name="ck_salary_emp_contrib_non_neg"
        ),
        Index("ix_salary_user_fy", "user_id", "financial_year"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    financial_year: Mapped[str] = mapped_column(
        String(7), nullable=False, default=DEFAULT_FINANCIAL_YEAR, index=True
    )
    employer_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    employment_start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    employment_end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    salary_frequency: Mapped[str] = mapped_column(
        String(20), nullable=False, default="annual"
    )

    # Salary components (summed into Gross Salary — excl. employer contributions)
    basic_salary: Mapped[Decimal] = mapped_column(
        Numeric(14, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )
    dearness_allowance: Mapped[Decimal] = mapped_column(
        Numeric(14, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )
    hra: Mapped[Decimal] = mapped_column(
        Numeric(14, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )
    special_allowance: Mapped[Decimal] = mapped_column(
        Numeric(14, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )
    other_allowances: Mapped[Decimal] = mapped_column(
        Numeric(14, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )
    bonus: Mapped[Decimal] = mapped_column(
        Numeric(14, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )
    commission: Mapped[Decimal] = mapped_column(
        Numeric(14, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )
    perquisites: Mapped[Decimal] = mapped_column(
        Numeric(14, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )
    other_salary_components: Mapped[Decimal] = mapped_column(
        Numeric(14, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )

    # Kept strictly separate from salary components
    employer_contributions: Mapped[Decimal] = mapped_column(
        Numeric(14, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )

    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    @property
    def gross_salary(self) -> Decimal:
        """Exact Decimal sum of salary components (excludes employer contributions)."""
        total = (
            to_decimal(self.basic_salary)
            + to_decimal(self.dearness_allowance)
            + to_decimal(self.hra)
            + to_decimal(self.special_allowance)
            + to_decimal(self.other_allowances)
            + to_decimal(self.bonus)
            + to_decimal(self.commission)
            + to_decimal(self.perquisites)
            + to_decimal(self.other_salary_components)
        )
        return to_decimal(total)

    @property
    def total_with_employer_contributions(self) -> Decimal:
        """Combined informational figure including employer contributions."""
        return to_decimal(self.gross_salary + to_decimal(self.employer_contributions))

    @property
    def frequency_label(self) -> str:
        return _SALARY_FREQ_LABELS.get(self.salary_frequency, self.salary_frequency)

    @property
    def display_title(self) -> str:
        return self.employer_name.strip() if self.employer_name else "Salary Record"


# ---------------------------------------------------------------------------
# 2. Other Income
# ---------------------------------------------------------------------------


class OtherIncome(db.Model):
    """Non-salary income entries categorised for distinct tax treatment later."""

    __tablename__ = "other_incomes"
    __table_args__ = (
        CheckConstraint(
            "category IN ('savings_interest', 'fd_interest', 'rd_interest', "
            "'other_interest', 'dividend', 'family_pension', "
            "'freelance_professional', 'business', 'agricultural', 'other')",
            name="ck_other_income_category",
        ),
        CheckConstraint("amount >= 0", name="ck_other_income_amount_non_neg"),
        Index("ix_other_user_fy_cat", "user_id", "financial_year", "category"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    financial_year: Mapped[str] = mapped_column(
        String(7), nullable=False, default=DEFAULT_FINANCIAL_YEAR, index=True
    )
    category: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    source_name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    @property
    def category_label(self) -> str:
        return _OTHER_CAT_LABELS.get(self.category, self.category)

    @property
    def display_title(self) -> str:
        return self.source_name


# ---------------------------------------------------------------------------
# 3. House Property / Rental Income
# ---------------------------------------------------------------------------


class HousePropertyIncome(db.Model):
    """Gross house-property details stored separately for Phase 4 computation."""

    __tablename__ = "house_property_incomes"
    __table_args__ = (
        CheckConstraint(
            "property_type IN ('residential', 'commercial', 'mixed', 'other')",
            name="ck_hp_property_type",
        ),
        CheckConstraint(
            "property_usage IN ('self_occupied', 'let_out', 'deemed_let_out')",
            name="ck_hp_property_usage",
        ),
        CheckConstraint(
            "ownership_share > 0 AND ownership_share <= 100",
            name="ck_hp_ownership_share_range",
        ),
        CheckConstraint("gross_annual_rent >= 0", name="ck_hp_rent_non_neg"),
        CheckConstraint("municipal_taxes_paid >= 0", name="ck_hp_muni_tax_non_neg"),
        CheckConstraint("home_loan_interest >= 0", name="ck_hp_loan_int_non_neg"),
        Index("ix_hp_user_fy", "user_id", "financial_year"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    financial_year: Mapped[str] = mapped_column(
        String(7), nullable=False, default=DEFAULT_FINANCIAL_YEAR, index=True
    )
    property_description: Mapped[str] = mapped_column(String(200), nullable=False)
    property_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="residential"
    )
    property_usage: Mapped[str] = mapped_column(
        String(32), nullable=False, default="self_occupied"
    )
    ownership_share: Mapped[Decimal] = mapped_column(
        Numeric(5, 2, asdecimal=True), nullable=False, default=Decimal("100.00")
    )
    gross_annual_rent: Mapped[Decimal] = mapped_column(
        Numeric(14, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )
    municipal_taxes_paid: Mapped[Decimal] = mapped_column(
        Numeric(14, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )
    home_loan_interest: Mapped[Decimal] = mapped_column(
        Numeric(14, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    @property
    def property_type_label(self) -> str:
        return _PROP_TYPE_LABELS.get(self.property_type, self.property_type)

    @property
    def property_usage_label(self) -> str:
        return _PROP_USAGE_LABELS.get(self.property_usage, self.property_usage)

    @property
    def gross_rent_share(self) -> Decimal:
        """Informational user share of gross annual rent (NOT taxable income)."""
        return to_decimal(
            to_decimal(self.gross_annual_rent)
            * (to_decimal(self.ownership_share) / Decimal("100"))
        )

    @property
    def display_title(self) -> str:
        return self.property_description


# ---------------------------------------------------------------------------
# 4. Capital Gains
# ---------------------------------------------------------------------------


class CapitalGain(db.Model):
    """Capital-asset disposal details preserved for Phase 4 special-rate engine.

    The taxpayer's ``gain_type`` selection (STCG/LTCG) is stored purely as
    entered metadata; authoritative holding-period and tax-rate determination
    will be performed in Phase 4.
    """

    __tablename__ = "capital_gains"
    __table_args__ = (
        CheckConstraint("gain_type IN ('stcg', 'ltcg')", name="ck_cg_gain_type"),
        CheckConstraint(
            "asset_category IN ('listed_equity', 'equity_mf', 'debt_mf', "
            "'property', 'gold', 'other')",
            name="ck_cg_asset_category",
        ),
        CheckConstraint("purchase_value >= 0", name="ck_cg_purchase_val_non_neg"),
        CheckConstraint("sale_value >= 0", name="ck_cg_sale_val_non_neg"),
        CheckConstraint("eligible_expenses >= 0", name="ck_cg_expenses_non_neg"),
        Index("ix_cg_user_fy_type", "user_id", "financial_year", "gain_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    financial_year: Mapped[str] = mapped_column(
        String(7), nullable=False, default=DEFAULT_FINANCIAL_YEAR, index=True
    )
    gain_type: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    asset_category: Mapped[str] = mapped_column(String(32), nullable=False)
    asset_description: Mapped[str] = mapped_column(String(200), nullable=False)
    purchase_date: Mapped[date] = mapped_column(Date, nullable=False)
    sale_date: Mapped[date] = mapped_column(Date, nullable=False)
    purchase_value: Mapped[Decimal] = mapped_column(
        Numeric(14, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )
    sale_value: Mapped[Decimal] = mapped_column(
        Numeric(14, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )
    eligible_expenses: Mapped[Decimal] = mapped_column(
        Numeric(14, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )
    acquisition_info: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    @property
    def gain_type_label(self) -> str:
        return _CG_TYPE_LABELS.get(self.gain_type, self.gain_type.upper())

    @property
    def asset_category_label(self) -> str:
        return _ASSET_CAT_LABELS.get(self.asset_category, self.asset_category)

    @property
    def holding_period_days(self) -> int:
        """Informational calendar days held between purchase and sale."""
        return (self.sale_date - self.purchase_date).days

    @property
    def raw_gain_loss(self) -> Decimal:
        """Raw entered gain/loss before indexation, exemptions, or tax rules."""
        return to_decimal(
            to_decimal(self.sale_value)
            - to_decimal(self.purchase_value)
            - to_decimal(self.eligible_expenses)
        )

    @property
    def display_title(self) -> str:
        return self.asset_description
