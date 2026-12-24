"""CRUD service for user-owned deduction entries with duplicate prevention."""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from typing import Any

from flask import abort
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models.deduction import Deduction
from app.models.income import OtherIncome, SalaryIncome
from app.models.user import User
from app.services.authorization import ensure_owner
from app.services.eligibility_service import (
    AggregatedDeductions,
    aggregate_deductions,
    compute_single_entry_eligibility,
)
from app.utils.financial_year import ZERO_MONEY, get_assessment_year, to_decimal


class DeductionServiceError(Exception):
    """Safe domain error for deduction operations."""


class DuplicateDeductionError(DeductionServiceError):
    """Raised when an identical deduction payment is submitted twice."""


def build_claim_fingerprint(
    *,
    user_id: int,
    financial_year: str,
    section: str,
    category: str,
    amount_paid: Decimal,
    payment_date: Any,
    description: str | None,
) -> str:
    """Compute a deterministic SHA-256 fingerprint to prevent duplicate claims."""
    payload = {
        "u": user_id,
        "fy": financial_year,
        "s": section,
        "c": category,
        "a": str(to_decimal(amount_paid)),
        "d": payment_date.isoformat() if payment_date else "",
        "t": (description or "").strip().lower(),
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True).encode("utf-8")
    ).hexdigest()


def get_salary_basic_da(user_id: int, financial_year: str) -> Decimal:
    """Return total Basic Salary + DA entered for ``user_id`` in ``financial_year``."""
    salaries = SalaryIncome.query.filter_by(
        user_id=user_id, financial_year=financial_year
    ).all()
    return to_decimal(
        sum(
            (to_decimal(s.basic_salary) + to_decimal(s.dearness_allowance) for s in salaries),
            ZERO_MONEY,
        )
    )


def get_interest_income_totals(user_id: int, financial_year: str) -> tuple[Decimal, Decimal]:
    """Return ``(savings_interest, total_deposit_interest)`` for 80TTA / 80TTB caps."""
    entries = OtherIncome.query.filter_by(
        user_id=user_id, financial_year=financial_year
    ).all()
    savings = ZERO_MONEY
    deposit_total = ZERO_MONEY
    for item in entries:
        amt = to_decimal(item.amount)
        if item.category == "savings_interest":
            savings += amt
            deposit_total += amt
        elif item.category in ("fd_interest", "rd_interest"):
            deposit_total += amt
    return to_decimal(savings), to_decimal(deposit_total)


def get_deduction_for_user(deduction_id: int, user_id: int) -> Deduction:
    """Load a deduction record and enforce strict ownership isolation."""
    record = db.session.get(Deduction, deduction_id)
    if record is None:
        abort(404)
    ensure_owner(record.user_id, acting_user_id=user_id)
    return record


def get_user_deduction_summary(user: User, financial_year: str) -> tuple[list[Deduction], AggregatedDeductions]:
    """Fetch all deductions for ``user`` in ``financial_year`` and aggregate eligibility."""
    records = (
        Deduction.query.filter_by(user_id=user.id, financial_year=financial_year)
        .order_by(Deduction.updated_at.desc())
        .all()
    )
    basic_da = get_salary_basic_da(user.id, financial_year)
    savings_int, deposit_int = get_interest_income_totals(user.id, financial_year)
    summary = aggregate_deductions(
        records,
        date_of_birth=user.date_of_birth,
        residential_status=user.residential_status,
        employment_type=user.employment_type,
        salary_basic_da=basic_da,
        savings_interest_income=savings_int,
        senior_deposit_interest_income=deposit_int,
    )
    return records, summary


def _extract_metadata(form: Any) -> dict[str, Any]:
    meta: dict[str, Any] = {}
    if getattr(form, "insured_age_group", None) and form.insured_age_group.data:
        meta["insured_age_group"] = form.insured_age_group.data
    if getattr(form, "employer_sector", None) and form.employer_sector.data:
        meta["employer_sector"] = form.employer_sector.data
    if getattr(form, "city_type", None) and form.city_type.data:
        meta["city_type"] = form.city_type.data
    if getattr(form, "payment_mode", None) and form.payment_mode.data:
        meta["payment_mode"] = form.payment_mode.data
    if getattr(form, "loan_start_date", None) and form.loan_start_date.data:
        meta["loan_start_date"] = form.loan_start_date.data.isoformat()
    if getattr(form, "disability_certified", None):
        meta["disability_certified"] = bool(form.disability_certified.data)

    # HRA-specific inputs
    for field_name in ("basic_plus_da", "hra_received", "rent_paid"):
        field = getattr(form, field_name, None)
        if field is not None and field.data is not None:
            meta[field_name] = str(to_decimal(field.data))
    return meta


def _commit_or_rollback(message: str) -> None:
    try:
        db.session.commit()
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise DeductionServiceError(message) from exc


def create_deduction(user: User, form: Any) -> tuple[Deduction, list[str]]:
    """Create a new deduction record after duplicate and eligibility checks."""
    fy = form.financial_year.data
    section = form.section.data
    category = form.deduction_category.data
    amount_paid = to_decimal(form.amount_paid.data)
    payment_date = form.payment_date.data
    description = (form.description.data or "").strip() or None
    supporting_ref = (form.supporting_reference.data or "").strip() or None
    metadata = _extract_metadata(form)

    fp = build_claim_fingerprint(
        user_id=user.id,
        financial_year=fy,
        section=section,
        category=category,
        amount_paid=amount_paid,
        payment_date=payment_date,
        description=description,
    )
    duplicate = Deduction.query.filter_by(
        user_id=user.id, financial_year=fy, claim_fingerprint=fp
    ).first()
    if duplicate is not None:
        raise DuplicateDeductionError(
            "An identical deduction payment has already been recorded for this financial year."
        )

    basic_da = get_salary_basic_da(user.id, fy)
    eligible, warnings = compute_single_entry_eligibility(
        section=section,
        category=category,
        amount_paid=amount_paid,
        metadata=metadata,
        date_of_birth=user.date_of_birth,
        residential_status=user.residential_status,
        salary_basic_da=basic_da,
    )

    record = Deduction(
        user_id=user.id,
        financial_year=fy,
        assessment_year=get_assessment_year(fy),
        section=section,
        deduction_category=category,
        amount_paid=amount_paid,
        eligible_amount=eligible,
        payment_date=payment_date,
        description=description,
        supporting_reference=supporting_ref,
        claim_fingerprint=fp,
    )
    record.set_metadata(metadata)
    db.session.add(record)
    _commit_or_rollback("Unable to save deduction entry. Please try again.")
    return record, warnings


def update_deduction(
    record: Deduction, user: User, form: Any
) -> tuple[Deduction, list[str]]:
    """Update a user-owned deduction record and recompute backend eligibility."""
    ensure_owner(record.user_id, acting_user_id=user.id)
    fy = form.financial_year.data
    section = form.section.data
    category = form.deduction_category.data
    amount_paid = to_decimal(form.amount_paid.data)
    payment_date = form.payment_date.data
    description = (form.description.data or "").strip() or None
    supporting_ref = (form.supporting_reference.data or "").strip() or None
    metadata = _extract_metadata(form)

    fp = build_claim_fingerprint(
        user_id=user.id,
        financial_year=fy,
        section=section,
        category=category,
        amount_paid=amount_paid,
        payment_date=payment_date,
        description=description,
    )
    duplicate = (
        Deduction.query.filter_by(
            user_id=user.id, financial_year=fy, claim_fingerprint=fp
        )
        .filter(Deduction.id != record.id)
        .first()
    )
    if duplicate is not None:
        raise DuplicateDeductionError(
            "Another identical deduction payment already exists for this financial year."
        )

    basic_da = get_salary_basic_da(user.id, fy)
    eligible, warnings = compute_single_entry_eligibility(
        section=section,
        category=category,
        amount_paid=amount_paid,
        metadata=metadata,
        date_of_birth=user.date_of_birth,
        residential_status=user.residential_status,
        salary_basic_da=basic_da,
    )

    record.financial_year = fy
    record.assessment_year = get_assessment_year(fy)
    record.section = section
    record.deduction_category = category
    record.amount_paid = amount_paid
    record.eligible_amount = eligible
    record.payment_date = payment_date
    record.description = description
    record.supporting_reference = supporting_ref
    record.claim_fingerprint = fp
    record.set_metadata(metadata)
    _commit_or_rollback("Unable to update deduction entry. Please try again.")
    return record, warnings


def delete_deduction(record: Deduction, user_id: int) -> None:
    """Safely delete a user-owned deduction record."""
    ensure_owner(record.user_id, acting_user_id=user_id)
    db.session.delete(record)
    _commit_or_rollback("Unable to delete deduction entry. Please try again.")
