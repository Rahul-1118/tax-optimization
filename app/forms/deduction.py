"""WTForms for Deduction Management and temporary Tax-Saving Scenarios."""

from __future__ import annotations

from decimal import Decimal

from flask_wtf import FlaskForm
from wtforms import (
    BooleanField,
    DateField,
    DecimalField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.fields.choices import SelectChoice
from wtforms.validators import DataRequired, Length, Optional, ValidationError

from app.models.deduction import (
    DEDUCTION_CATEGORY_CHOICES,
    DEDUCTION_SECTION_CHOICES,
)
from app.utils.financial_year import DEFAULT_FINANCIAL_YEAR, get_fy_choices, is_valid_fy

_MAX_AMOUNT = Decimal("99999999999.99")


def _non_neg(_form: FlaskForm, field: DecimalField) -> None:
    if field.data is None:
        return
    if field.data < Decimal("0"):
        raise ValidationError("Amount cannot be negative.")
    if field.data > _MAX_AMOUNT:
        raise ValidationError("Amount exceeds the maximum supported value.")


def _validate_fy(_form: FlaskForm, field: SelectField) -> None:
    if not is_valid_fy(field.data):
        raise ValidationError("Please select a valid Indian financial year.")


def _choices(pairs: list[tuple[str, str]]) -> list[SelectChoice]:
    return [SelectChoice(v, lbl) for v, lbl in pairs]


class DeductionForm(FlaskForm):
    """Unified form for adding or editing any supported deduction entry."""

    financial_year = SelectField(
        "Financial Year",
        choices=lambda: _choices(get_fy_choices()),
        default=DEFAULT_FINANCIAL_YEAR,
        validators=[DataRequired(), _validate_fy],
    )
    section = SelectField(
        "Tax Section",
        choices=_choices(DEDUCTION_SECTION_CHOICES),
        validators=[DataRequired(message="Please select a section.")],
    )
    deduction_category = SelectField(
        "Deduction Category",
        choices=_choices(DEDUCTION_CATEGORY_CHOICES),
        validators=[DataRequired(message="Please select a category.")],
    )
    amount_paid = DecimalField(
        "Amount Paid / Invested (₹)",
        places=2,
        validators=[DataRequired(message="Enter the amount paid."), _non_neg],
    )
    payment_date = DateField(
        "Payment / Investment Date (optional)",
        format="%Y-%m-%d",
        validators=[Optional()],
    )
    description = StringField(
        "Description / Organisation (optional)",
        validators=[Optional(), Length(max=250)],
    )
    supporting_reference = StringField(
        "Supporting Reference (optional)",
        validators=[Optional(), Length(max=120)],
    )

    # Section-specific metadata fields (optional, validated on backend)
    insured_age_group = SelectField(
        "Insured Person Age Group (80D only)",
        choices=_choices([
            ("below_60", "Below 60 Years"),
            ("senior", "Senior Citizen (60+ Years)"),
        ]),
        default="below_60",
        validators=[Optional()],
    )
    employer_sector = SelectField(
        "Employer Sector (80CCD(2) only)",
        choices=_choices([
            ("private", "Private / Non-Government (10% Old / 14% New)"),
            ("government", "Central / State Government (14% Both Regimes)"),
        ]),
        default="private",
        validators=[Optional()],
    )
    payment_mode = SelectField(
        "Payment Mode (80G only)",
        choices=_choices([
            ("non_cash", "Bank Transfer / Cheque / Digital"),
            ("cash", "Cash (capped at ₹2,000 for 80G)"),
        ]),
        default="non_cash",
        validators=[Optional()],
    )
    loan_start_date = DateField(
        "Loan Repayment Start Date (80E only)",
        format="%Y-%m-%d",
        validators=[Optional()],
    )
    disability_certified = BooleanField(
        "Confirm valid disability eligibility certificate exists (80U / 80DD — do not upload documents)"
    )

    # HRA Section 10(13A) fields
    city_type = SelectField(
        "City Type (HRA only)",
        choices=_choices([
            ("non_metro", "Non-Metro (40% cap)"),
            ("metro", "Metro: Delhi / Mumbai / Kolkata / Chennai (50% cap)"),
        ]),
        default="non_metro",
        validators=[Optional()],
    )
    basic_plus_da = DecimalField(
        "Basic + DA for Rental Period (₹ — HRA only)",
        places=2,
        default=Decimal("0.00"),
        validators=[Optional(), _non_neg],
    )
    hra_received = DecimalField(
        "Actual HRA Received (₹ — HRA only)",
        places=2,
        default=Decimal("0.00"),
        validators=[Optional(), _non_neg],
    )
    rent_paid = DecimalField(
        "Actual Rent Paid (₹ — HRA only)",
        places=2,
        default=Decimal("0.00"),
        validators=[Optional(), _non_neg],
    )

    submit = SubmitField("Save Deduction")


class ScenarioForm(FlaskForm):
    """Temporary, non-mutating deduction scenario exploration form."""

    extra_80c = DecimalField(
        "Additional Section 80C (₹)",
        places=2,
        default=Decimal("0.00"),
        validators=[Optional(), _non_neg],
    )
    extra_80d = DecimalField(
        "Additional Section 80D (₹)",
        places=2,
        default=Decimal("0.00"),
        validators=[Optional(), _non_neg],
    )
    extra_80ccd_1b = DecimalField(
        "Additional Section 80CCD(1B) NPS (₹)",
        places=2,
        default=Decimal("0.00"),
        validators=[Optional(), _non_neg],
    )
    extra_80ccd_2 = DecimalField(
        "Additional Section 80CCD(2) Employer NPS (₹)",
        places=2,
        default=Decimal("0.00"),
        validators=[Optional(), _non_neg],
    )
    extra_hra = DecimalField(
        "Additional Eligible HRA Exemption (₹)",
        places=2,
        default=Decimal("0.00"),
        validators=[Optional(), _non_neg],
    )
    extra_other = DecimalField(
        "Additional Other Old-Regime Deductions (₹)",
        places=2,
        default=Decimal("0.00"),
        validators=[Optional(), _non_neg],
    )
    submit = SubmitField("Compare Temporary Scenario")
