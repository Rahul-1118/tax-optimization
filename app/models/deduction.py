"""Database model for taxpayer deduction entries (Phase 5).

Stores claimed amounts, backend-computed eligible amounts, and structured
non-sensitive eligibility metadata. Never stores medical documents, policy
numbers, PAN, Aadhaar, or bank details.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Final

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db
from app.utils.financial_year import DEFAULT_FINANCIAL_YEAR, get_assessment_year


def _utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


DEDUCTION_SECTION_CHOICES: Final[list[tuple[str, str]]] = [
    ("80C", "Section 80C (Investments & Principal)"),
    ("80CCC", "Section 80CCC (Pension Funds)"),
    ("80CCD_1", "Section 80CCD(1) (NPS Employee / Self)"),
    ("80CCD_1B", "Section 80CCD(1B) (Additional NPS)"),
    ("80CCD_2", "Section 80CCD(2) (Employer NPS Contribution)"),
    ("80D", "Section 80D (Health Insurance & Medical)"),
    ("80E", "Section 80E (Education Loan Interest)"),
    ("80G", "Section 80G (Eligible Donations)"),
    ("80TTA", "Section 80TTA (Savings Interest — Below 60)"),
    ("80TTB", "Section 80TTB (Deposit Interest — Seniors 60+)"),
    ("80U", "Section 80U (Self Disability)"),
    ("80DD", "Section 80DD (Dependent with Disability)"),
    ("24B", "Section 24(b) (Home-Loan Interest — Reference)"),
    ("10_13A_HRA", "Section 10(13A) (HRA Exemption)"),
]

DEDUCTION_CATEGORY_CHOICES: Final[list[tuple[str, str]]] = [
    # 80C / 80CCE
    ("epf", "Employees' Provident Fund (EPF)"),
    ("ppf", "Public Provident Fund (PPF)"),
    ("elss", "Equity Linked Savings Scheme (ELSS)"),
    ("lic", "Life Insurance Premium"),
    ("nsc", "National Savings Certificate (NSC)"),
    ("tax_saving_fd", "5-Year Tax-Saving Fixed Deposit"),
    ("tuition_fees", "Eligible Children Tuition Fees"),
    ("home_loan_principal", "Home Loan Principal Repayment"),
    ("other_80c", "Other Eligible Section 80C / 80CCC"),
    # 80CCD
    ("nps_employee", "NPS Employee / Self Contribution"),
    ("nps_additional", "NPS Additional Tier-I Contribution"),
    ("nps_employer", "NPS Employer Contribution"),
    # 80D
    ("self_family_insurance", "80D — Self & Family Health Insurance"),
    ("parents_insurance", "80D — Parents Health Insurance"),
    ("preventive_checkup", "80D — Preventive Health Check-up"),
    ("senior_medical_exp", "80D — Uninsured Senior Medical Expenditure"),
    # 80E
    ("education_loan", "80E — Higher Education Loan Interest"),
    # 80G
    ("donation_100_no_limit", "80G — 100% Deduction (No Qualifying Limit)"),
    ("donation_50_no_limit", "80G — 50% Deduction (No Qualifying Limit)"),
    ("donation_100_limit", "80G — 100% Deduction (Subject to Qualifying Limit)"),
    ("donation_50_limit", "80G — 50% Deduction (Subject to Qualifying Limit)"),
    # 80TTA / 80TTB
    ("savings_interest", "80TTA — Savings Account Interest"),
    ("senior_interest", "80TTB — Senior Deposit Interest"),
    # 80U / 80DD
    ("self_disability", "80U — Normal Disability (40%–79%)"),
    ("self_severe_disability", "80U — Severe Disability (80%+)"),
    ("dependent_disability", "80DD — Dependent Normal Disability (40%–79%)"),
    ("dependent_severe_disability", "80DD — Dependent Severe Disability (80%+)"),
    # 24(b) & HRA
    ("home_loan_interest", "24(b) — Home Loan Interest (Tracked in House Property)"),
    ("hra_exemption", "10(13A) — House Rent Allowance (HRA)"),
]

_SECTION_LABELS = dict(DEDUCTION_SECTION_CHOICES)
_CATEGORY_LABELS = dict(DEDUCTION_CATEGORY_CHOICES)

VALID_DEDUCTION_SECTIONS: Final[tuple[str, ...]] = tuple(
    value for value, _ in DEDUCTION_SECTION_CHOICES
)
VALID_DEDUCTION_CATEGORIES: Final[tuple[str, ...]] = tuple(
    value for value, _ in DEDUCTION_CATEGORY_CHOICES
)


class Deduction(db.Model):
    """Individual taxpayer deduction or exemption claim entry."""

    __tablename__ = "deductions"
    __table_args__ = (
        CheckConstraint("amount_paid >= 0", name="ck_deductions_amount_paid_non_neg"),
        CheckConstraint("eligible_amount >= 0", name="ck_deductions_eligible_non_neg"),
        Index("ix_deductions_user_fy_sec", "user_id", "financial_year", "section"),
        Index("ix_deductions_fingerprint", "user_id", "financial_year", "claim_fingerprint"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    financial_year: Mapped[str] = mapped_column(
        String(7), nullable=False, default=DEFAULT_FINANCIAL_YEAR, index=True
    )
    assessment_year: Mapped[str] = mapped_column(
        String(7), nullable=False, default=lambda: get_assessment_year(DEFAULT_FINANCIAL_YEAR)
    )
    section: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    deduction_category: Mapped[str] = mapped_column(String(48), nullable=False)
    amount_paid: Mapped[Decimal] = mapped_column(
        Numeric(14, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )
    # Always calculated on the backend — never trusted from client JS
    eligible_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )
    payment_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    description: Mapped[str | None] = mapped_column(String(250), nullable=True)
    supporting_reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    metadata_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    claim_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    def get_metadata(self) -> dict[str, Any]:
        if not self.metadata_json:
            return {}
        try:
            data = json.loads(self.metadata_json)
            return data if isinstance(data, dict) else {}
        except (TypeError, ValueError):
            return {}

    def set_metadata(self, data: dict[str, Any]) -> None:
        self.metadata_json = json.dumps(data, sort_keys=True) if data else None

    @property
    def section_label(self) -> str:
        return _SECTION_LABELS.get(self.section, self.section)

    @property
    def category_label(self) -> str:
        return _CATEGORY_LABELS.get(self.deduction_category, self.deduction_category)

    @property
    def display_title(self) -> str:
        return self.description.strip() if self.description else self.category_label
