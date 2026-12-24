"""Business logic service for Income Management CRUD and overview aggregations.

Strictly uses Python ``Decimal`` for all monetary sums. Never computes final
taxable income, exemptions, indexation, or tax liabilities (deferred to Phase 4).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, Final

from flask import abort
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models.income import (
    CapitalGain,
    HousePropertyIncome,
    OtherIncome,
    SalaryIncome,
)
from app.services.authorization import ensure_owner
from app.utils.financial_year import ZERO_MONEY, to_decimal

RECORD_MODEL_MAP: Final[dict[str, type[Any]]] = {
    "salary": SalaryIncome,
    "other": OtherIncome,
    "house_property": HousePropertyIncome,
    "capital_gains": CapitalGain,
}

RECORD_TYPE_LABELS: Final[dict[str, str]] = {
    "salary": "Salary Income",
    "other": "Other Income",
    "house_property": "House Property",
    "capital_gains": "Capital Gains",
}


class IncomeServiceError(Exception):
    """Safe domain-level error for income operations."""


@dataclass(frozen=True)
class UnifiedIncomeRow:
    """Normalised row representation for the overview recent-records list."""

    record_type: str
    record_type_label: str
    record_id: int
    title: str
    subtitle: str
    financial_year: str
    amount: Decimal
    amount_note: str
    updated_at: datetime


def get_record_model(record_type: str) -> type[Any]:
    """Return the SQLAlchemy model class for ``record_type`` or abort 404."""
    model = RECORD_MODEL_MAP.get(record_type)
    if model is None:
        abort(404)
    return model


def get_record_for_user(record_type: str, record_id: int, user_id: int) -> Any:
    """Load an income record and strictly enforce owner isolation.

    Returns 404 if the record does not exist, or 403 if owned by another user.
    """
    model = get_record_model(record_type)
    record = db.session.get(model, record_id)
    if record is None:
        abort(404)
    ensure_owner(record.user_id, acting_user_id=user_id)
    return record


def _commit_or_rollback(error_message: str) -> None:
    try:
        db.session.commit()
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise IncomeServiceError(error_message) from exc


# ---------------------------------------------------------------------------
# Salary CRUD
# ---------------------------------------------------------------------------


def apply_salary_form(record: SalaryIncome, form: Any) -> SalaryIncome:
    record.financial_year = form.financial_year.data
    record.employer_name = (form.employer_name.data or "").strip() or None
    record.salary_frequency = form.salary_frequency.data
    record.employment_start_date = form.employment_start_date.data
    record.employment_end_date = form.employment_end_date.data
    record.basic_salary = to_decimal(form.basic_salary.data)
    record.dearness_allowance = to_decimal(form.dearness_allowance.data)
    record.hra = to_decimal(form.hra.data)
    record.special_allowance = to_decimal(form.special_allowance.data)
    record.other_allowances = to_decimal(form.other_allowances.data)
    record.bonus = to_decimal(form.bonus.data)
    record.commission = to_decimal(form.commission.data)
    record.perquisites = to_decimal(form.perquisites.data)
    record.other_salary_components = to_decimal(form.other_salary_components.data)
    record.employer_contributions = to_decimal(form.employer_contributions.data)
    record.notes = (form.notes.data or "").strip() or None
    return record


def create_salary(user_id: int, form: Any) -> SalaryIncome:
    record = SalaryIncome(user_id=user_id)
    apply_salary_form(record, form)
    db.session.add(record)
    _commit_or_rollback("Could not save the salary record. Please try again.")
    return record


def update_salary(record: SalaryIncome, form: Any) -> SalaryIncome:
    apply_salary_form(record, form)
    _commit_or_rollback("Could not update the salary record. Please try again.")
    return record


# ---------------------------------------------------------------------------
# Other Income CRUD
# ---------------------------------------------------------------------------


def apply_other_income_form(record: OtherIncome, form: Any) -> OtherIncome:
    record.financial_year = form.financial_year.data
    record.category = form.category.data
    record.source_name = (form.source_name.data or "").strip()
    record.amount = to_decimal(form.amount.data)
    record.description = (form.description.data or "").strip() or None
    return record


def create_other_income(user_id: int, form: Any) -> OtherIncome:
    record = OtherIncome(user_id=user_id)
    apply_other_income_form(record, form)
    db.session.add(record)
    _commit_or_rollback("Could not save the income entry. Please try again.")
    return record


def update_other_income(record: OtherIncome, form: Any) -> OtherIncome:
    apply_other_income_form(record, form)
    _commit_or_rollback("Could not update the income entry. Please try again.")
    return record


# ---------------------------------------------------------------------------
# House Property CRUD
# ---------------------------------------------------------------------------


def apply_house_property_form(
    record: HousePropertyIncome, form: Any
) -> HousePropertyIncome:
    record.financial_year = form.financial_year.data
    record.property_description = (form.property_description.data or "").strip()
    record.property_type = form.property_type.data
    record.property_usage = form.property_usage.data
    record.ownership_share = to_decimal(form.ownership_share.data)
    record.gross_annual_rent = to_decimal(form.gross_annual_rent.data)
    record.municipal_taxes_paid = to_decimal(form.municipal_taxes_paid.data)
    record.home_loan_interest = to_decimal(form.home_loan_interest.data)
    return record


def create_house_property(user_id: int, form: Any) -> HousePropertyIncome:
    record = HousePropertyIncome(user_id=user_id)
    apply_house_property_form(record, form)
    db.session.add(record)
    _commit_or_rollback("Could not save the house property record. Please try again.")
    return record


def update_house_property(
    record: HousePropertyIncome, form: Any
) -> HousePropertyIncome:
    apply_house_property_form(record, form)
    _commit_or_rollback("Could not update the house property record. Please try again.")
    return record


# ---------------------------------------------------------------------------
# Capital Gains CRUD
# ---------------------------------------------------------------------------


def apply_capital_gain_form(record: CapitalGain, form: Any) -> CapitalGain:
    record.financial_year = form.financial_year.data
    record.gain_type = form.gain_type.data
    record.asset_category = form.asset_category.data
    record.asset_description = (form.asset_description.data or "").strip()
    record.purchase_date = form.purchase_date.data
    record.sale_date = form.sale_date.data
    record.purchase_value = to_decimal(form.purchase_value.data)
    record.sale_value = to_decimal(form.sale_value.data)
    record.eligible_expenses = to_decimal(form.eligible_expenses.data)
    record.acquisition_info = (form.acquisition_info.data or "").strip() or None
    return record


def create_capital_gain(user_id: int, form: Any) -> CapitalGain:
    record = CapitalGain(user_id=user_id)
    apply_capital_gain_form(record, form)
    db.session.add(record)
    _commit_or_rollback("Could not save the capital gain record. Please try again.")
    return record


def update_capital_gain(record: CapitalGain, form: Any) -> CapitalGain:
    apply_capital_gain_form(record, form)
    _commit_or_rollback("Could not update the capital gain record. Please try again.")
    return record


def delete_income_record(record: Any, user_id: int) -> None:
    """Safely delete a user-owned income record."""
    ensure_owner(record.user_id, acting_user_id=user_id)
    db.session.delete(record)
    _commit_or_rollback("Could not delete the selected record. Please try again.")


# ---------------------------------------------------------------------------
# Overview Aggregation (Gross / Entered Figures Only)
# ---------------------------------------------------------------------------


def build_income_overview(
    user_id: int,
    financial_year: str,
    category_filter: str = "all",
) -> dict[str, Any]:
    """Aggregate exact gross/entered income figures for a user and financial year."""
    salary_records = (
        SalaryIncome.query.filter_by(user_id=user_id, financial_year=financial_year)
        .order_by(SalaryIncome.updated_at.desc())
        .all()
    )
    other_records = (
        OtherIncome.query.filter_by(user_id=user_id, financial_year=financial_year)
        .order_by(OtherIncome.updated_at.desc())
        .all()
    )
    property_records = (
        HousePropertyIncome.query.filter_by(
            user_id=user_id, financial_year=financial_year
        )
        .order_by(HousePropertyIncome.updated_at.desc())
        .all()
    )
    cg_records = (
        CapitalGain.query.filter_by(user_id=user_id, financial_year=financial_year)
        .order_by(CapitalGain.updated_at.desc())
        .all()
    )

    salary_total = sum((r.gross_salary for r in salary_records), ZERO_MONEY)
    employer_contributions_total = sum(
        (to_decimal(r.employer_contributions) for r in salary_records), ZERO_MONEY
    )
    other_total = sum((to_decimal(r.amount) for r in other_records), ZERO_MONEY)
    hp_gross_rent_total = sum(
        (to_decimal(r.gross_annual_rent) for r in property_records), ZERO_MONEY
    )
    hp_rent_share_total = sum(
        (r.gross_rent_share for r in property_records), ZERO_MONEY
    )
    hp_loan_interest_total = sum(
        (to_decimal(r.home_loan_interest) for r in property_records), ZERO_MONEY
    )
    cg_sale_total = sum((to_decimal(r.sale_value) for r in cg_records), ZERO_MONEY)
    cg_raw_net_total = sum((r.raw_gain_loss for r in cg_records), ZERO_MONEY)

    # Gross entered total (explicitly NOT final taxable income).
    # Positive raw capital gains are tracked separately in breakdown; we sum
    # entered salary + other + user's gross rent share + raw net capital gains
    # strictly as a recorded-entries indicator.
    total_recorded_income = to_decimal(
        salary_total + other_total + hp_rent_share_total + max(cg_raw_net_total, ZERO_MONEY)
    )

    breakdown = [
        {
            "key": "salary",
            "label": "Gross Salary (excl. employer contrib.)",
            "count": len(salary_records),
            "amount": to_decimal(salary_total),
            "amount_float": float(to_decimal(salary_total)),
        },
        {
            "key": "other",
            "label": "Other Income (Gross)",
            "count": len(other_records),
            "amount": to_decimal(other_total),
            "amount_float": float(to_decimal(other_total)),
        },
        {
            "key": "house_property",
            "label": "House Property (Gross Rent Share)",
            "count": len(property_records),
            "amount": to_decimal(hp_rent_share_total),
            "amount_float": float(to_decimal(hp_rent_share_total)),
        },
        {
            "key": "capital_gains",
            "label": "Capital Gains (Raw Net Gain)",
            "count": len(cg_records),
            "amount": to_decimal(max(cg_raw_net_total, ZERO_MONEY)),
            "amount_float": float(to_decimal(max(cg_raw_net_total, ZERO_MONEY))),
        },
    ]

    unified_rows: list[UnifiedIncomeRow] = []

    if category_filter in {"all", "salary"}:
        for r in salary_records:
            unified_rows.append(
                UnifiedIncomeRow(
                    record_type="salary",
                    record_type_label=RECORD_TYPE_LABELS["salary"],
                    record_id=r.id,
                    title=r.display_title,
                    subtitle=f"{r.frequency_label} salary components",
                    financial_year=r.financial_year,
                    amount=r.gross_salary,
                    amount_note="Gross (excl. emp. contrib.)",
                    updated_at=r.updated_at,
                )
            )
    if category_filter in {"all", "other"}:
        for r in other_records:
            unified_rows.append(
                UnifiedIncomeRow(
                    record_type="other",
                    record_type_label=RECORD_TYPE_LABELS["other"],
                    record_id=r.id,
                    title=r.display_title,
                    subtitle=r.category_label,
                    financial_year=r.financial_year,
                    amount=to_decimal(r.amount),
                    amount_note="Gross entered",
                    updated_at=r.updated_at,
                )
            )
    if category_filter in {"all", "house_property"}:
        for r in property_records:
            unified_rows.append(
                UnifiedIncomeRow(
                    record_type="house_property",
                    record_type_label=RECORD_TYPE_LABELS["house_property"],
                    record_id=r.id,
                    title=r.display_title,
                    subtitle=f"{r.property_usage_label} · {r.ownership_share:.0f}% share",
                    financial_year=r.financial_year,
                    amount=r.gross_rent_share,
                    amount_note="Gross rent share",
                    updated_at=r.updated_at,
                )
            )
    if category_filter in {"all", "capital_gains"}:
        for r in cg_records:
            unified_rows.append(
                UnifiedIncomeRow(
                    record_type="capital_gains",
                    record_type_label=RECORD_TYPE_LABELS["capital_gains"],
                    record_id=r.id,
                    title=r.display_title,
                    subtitle=f"{r.gain_type.upper()} · {r.asset_category_label}",
                    financial_year=r.financial_year,
                    amount=r.raw_gain_loss,
                    amount_note="Raw gain/loss",
                    updated_at=r.updated_at,
                )
            )

    unified_rows.sort(key=lambda item: item.updated_at, reverse=True)

    total_record_count = (
        len(salary_records) + len(other_records) + len(property_records) + len(cg_records)
    )

    return {
        "financial_year": financial_year,
        "category_filter": category_filter,
        "salary_total": to_decimal(salary_total),
        "employer_contributions_total": to_decimal(employer_contributions_total),
        "other_total": to_decimal(other_total),
        "hp_gross_rent_total": to_decimal(hp_gross_rent_total),
        "hp_rent_share_total": to_decimal(hp_rent_share_total),
        "hp_loan_interest_total": to_decimal(hp_loan_interest_total),
        "cg_count": len(cg_records),
        "cg_sale_total": to_decimal(cg_sale_total),
        "cg_raw_net_total": to_decimal(cg_raw_net_total),
        "total_recorded_income": total_recorded_income,
        "total_record_count": total_record_count,
        "category_breakdown": breakdown,
        "has_chart_data": any(item["amount"] > 0 for item in breakdown),
        "records": unified_rows,
    }
