"""WTForms definitions and strict Decimal/date validators for income records."""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Final

from flask_wtf import FlaskForm
from wtforms import (
    DateField,
    DecimalField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.fields.choices import SelectChoice
from wtforms.validators import DataRequired, Length, Optional, ValidationError

from app.models.income import (
    ASSET_CATEGORY_CHOICES,
    CAPITAL_GAIN_TYPE_CHOICES,
    OTHER_INCOME_CATEGORY_CHOICES,
    PROPERTY_TYPE_CHOICES,
    PROPERTY_USAGE_CHOICES,
    SALARY_FREQUENCY_CHOICES,
)
from app.utils.financial_year import (
    DEFAULT_FINANCIAL_YEAR,
    get_fy_choices,
    is_valid_fy,
)

MAX_MONEY_AMOUNT: Final[Decimal] = Decimal("99999999999.99")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _validate_clean_text(_form: FlaskForm, field: StringField | TextAreaField) -> None:
    value = field.data or ""
    if _CONTROL_CHARS_RE.search(value):
        raise ValidationError("Invalid control characters detected in this field.")


def _validate_financial_year(_form: FlaskForm, field: SelectField) -> None:
    if not is_valid_fy(field.data):
        raise ValidationError("Please select a valid Indian financial year.")


def _non_negative_money(max_amount: Decimal = MAX_MONEY_AMOUNT):
    """Validator ensuring a Decimal field is non-negative and fits Numeric(14, 2)."""

    def _validator(_form: FlaskForm, field: DecimalField) -> None:
        val = field.data
        if val is None:
            return
        if val < Decimal("0"):
            raise ValidationError("Amount cannot be negative.")
        if val > max_amount:
            raise ValidationError("Amount exceeds the maximum supported value.")

    return _validator


def _positive_money_if_present():
    def _validator(_form: FlaskForm, field: DecimalField) -> None:
        val = field.data
        if val is None:
            return
        if val < Decimal("0"):
            raise ValidationError("Amount cannot be negative.")
        if val > MAX_MONEY_AMOUNT:
            raise ValidationError("Amount exceeds the maximum supported value.")

    return _validator


def _ownership_percentage_range(_form: FlaskForm, field: DecimalField) -> None:
    val = field.data
    if val is None:
        raise ValidationError("Ownership share is required.")
    if val <= Decimal("0") or val > Decimal("100"):
        raise ValidationError("Ownership share must be greater than 0% and at most 100%.")


def _fy_select_choices() -> list[SelectChoice]:
    return [SelectChoice(value, label) for value, label in get_fy_choices()]


def _to_select_choices(pairs: list[tuple[str, str]]) -> list[SelectChoice]:
    return [SelectChoice(value, label) for value, label in pairs]


def _money_field(label: str, default: Decimal = Decimal("0.00")) -> DecimalField:
    return DecimalField(
        label,
        places=2,
        default=default,
        validators=[Optional(), _non_negative_money()],
    )


class SalaryIncomeForm(FlaskForm):
    """Salary income entry form keeping employer contributions strictly separate."""

    financial_year = SelectField(
        "Financial Year",
        choices=_fy_select_choices,
        default=DEFAULT_FINANCIAL_YEAR,
        validators=[DataRequired(), _validate_financial_year],
    )
    employer_name = StringField(
        "Employer Name (optional)",
        validators=[Optional(), Length(max=160), _validate_clean_text],
    )
    salary_frequency = SelectField(
        "Salary Frequency",
        choices=_to_select_choices(SALARY_FREQUENCY_CHOICES),
        default="annual",
        validators=[DataRequired()],
    )
    employment_start_date = DateField(
        "Employment Start Date (optional)",
        format="%Y-%m-%d",
        validators=[Optional()],
    )
    employment_end_date = DateField(
        "Employment End Date (optional)",
        format="%Y-%m-%d",
        validators=[Optional()],
    )

    basic_salary = _money_field("Basic Salary (₹)")
    dearness_allowance = _money_field("Dearness Allowance (DA) (₹)")
    hra = _money_field("House Rent Allowance (HRA) (₹)")
    special_allowance = _money_field("Special Allowance (₹)")
    other_allowances = _money_field("Other Allowances (₹)")
    bonus = _money_field("Bonus (₹)")
    commission = _money_field("Commission (₹)")
    perquisites = _money_field("Perquisites (₹)")
    other_salary_components = _money_field("Other Salary Components (₹)")
    employer_contributions = _money_field("Employer Contributions (PF/NPS etc.) (₹)")

    notes = TextAreaField(
        "Notes (optional)",
        validators=[Optional(), Length(max=500), _validate_clean_text],
    )
    submit = SubmitField("Save Salary Record")

    def validate_employment_end_date(self, field: DateField) -> None:
        start = self.employment_start_date.data
        end = field.data
        if start and end and end < start:
            raise ValidationError("Employment end date cannot be earlier than start date.")


class OtherIncomeForm(FlaskForm):
    """Non-salary income entry form with distinct tax-planning categories."""

    financial_year = SelectField(
        "Financial Year",
        choices=_fy_select_choices,
        default=DEFAULT_FINANCIAL_YEAR,
        validators=[DataRequired(), _validate_financial_year],
    )
    category = SelectField(
        "Income Category",
        choices=_to_select_choices(OTHER_INCOME_CATEGORY_CHOICES),
        validators=[DataRequired(message="Please select an income category.")],
    )
    source_name = StringField(
        "Source / Payer Name",
        validators=[
            DataRequired(message="Source name is required."),
            Length(min=2, max=160),
            _validate_clean_text,
        ],
    )
    amount = DecimalField(
        "Gross Amount (₹)",
        places=2,
        validators=[
            DataRequired(message="Please enter a valid monetary amount."),
            _positive_money_if_present(),
        ],
    )
    description = TextAreaField(
        "Description (optional)",
        validators=[Optional(), Length(max=500), _validate_clean_text],
    )
    submit = SubmitField("Save Other Income")


class HousePropertyIncomeForm(FlaskForm):
    """Gross house-property / rental income details form."""

    financial_year = SelectField(
        "Financial Year",
        choices=_fy_select_choices,
        default=DEFAULT_FINANCIAL_YEAR,
        validators=[DataRequired(), _validate_financial_year],
    )
    property_description = StringField(
        "Property Description",
        validators=[
            DataRequired(message="Property description is required."),
            Length(min=2, max=200),
            _validate_clean_text,
        ],
    )
    property_type = SelectField(
        "Property Type",
        choices=_to_select_choices(PROPERTY_TYPE_CHOICES),
        default="residential",
        validators=[DataRequired()],
    )
    property_usage = SelectField(
        "Property Usage",
        choices=_to_select_choices(PROPERTY_USAGE_CHOICES),
        default="self_occupied",
        validators=[DataRequired()],
    )
    ownership_share = DecimalField(
        "Ownership Share (%)",
        places=2,
        default=Decimal("100.00"),
        validators=[
            DataRequired(message="Ownership share is required."),
            _ownership_percentage_range,
        ],
    )
    gross_annual_rent = _money_field("Gross Annual Rent (₹)")
    municipal_taxes_paid = _money_field("Municipal Taxes Paid (₹)")
    home_loan_interest = _money_field("Interest on Home Loan (₹)")
    submit = SubmitField("Save Property Record")


class CapitalGainForm(FlaskForm):
    """Capital-asset disposal details form (no automatic tax-rate determination)."""

    financial_year = SelectField(
        "Financial Year",
        choices=_fy_select_choices,
        default=DEFAULT_FINANCIAL_YEAR,
        validators=[DataRequired(), _validate_financial_year],
    )
    gain_type = SelectField(
        "Entry Classification",
        choices=_to_select_choices(CAPITAL_GAIN_TYPE_CHOICES),
        validators=[DataRequired(message="Please select STCG or LTCG.")],
    )
    asset_category = SelectField(
        "Asset Category",
        choices=_to_select_choices(ASSET_CATEGORY_CHOICES),
        validators=[DataRequired(message="Please select an asset category.")],
    )
    asset_description = StringField(
        "Asset Description",
        validators=[
            DataRequired(message="Asset description is required."),
            Length(min=2, max=200),
            _validate_clean_text,
        ],
    )
    purchase_date = DateField(
        "Purchase / Acquisition Date",
        format="%Y-%m-%d",
        validators=[DataRequired(message="Purchase date is required.")],
    )
    sale_date = DateField(
        "Sale / Transfer Date",
        format="%Y-%m-%d",
        validators=[DataRequired(message="Sale date is required.")],
    )
    purchase_value = DecimalField(
        "Purchase Value (₹)",
        places=2,
        validators=[
            DataRequired(message="Purchase value is required."),
            _non_negative_money(),
        ],
    )
    sale_value = DecimalField(
        "Sale Value (₹)",
        places=2,
        validators=[
            DataRequired(message="Sale value is required."),
            _non_negative_money(),
        ],
    )
    eligible_expenses = _money_field("Eligible Transfer Expenses (₹)")
    acquisition_info = TextAreaField(
        "Acquisition Information (optional)",
        validators=[Optional(), Length(max=500), _validate_clean_text],
    )
    submit = SubmitField("Save Capital Gain Record")

    def validate_sale_date(self, field: DateField) -> None:
        purchase = self.purchase_date.data
        sale = field.data
        if purchase and sale and sale < purchase:
            raise ValidationError("Sale date cannot be earlier than purchase date.")
