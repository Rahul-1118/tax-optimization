"""WTForms definitions and strict server-side validators for authentication."""

from __future__ import annotations

import re
from datetime import date

from flask_wtf import FlaskForm
from wtforms import (
    BooleanField,
    DateField,
    PasswordField,
    SelectField,
    StringField,
    SubmitField,
)
from wtforms.fields.choices import SelectChoice
from wtforms.validators import DataRequired, EqualTo, Length, Optional, ValidationError

from app.models.user import (
    EMPLOYMENT_TYPE_CHOICES,
    RESIDENTIAL_STATUS_CHOICES,
    normalize_email,
)

# Strict practical email regex (avoids external email-validator dependency while
# catching malformed addresses, spaces, double dots, and missing TLDs).
_EMAIL_RE = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$"
)
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")
_PHONE_ALLOWED_RE = re.compile(r"^\+?[0-9][0-9\s\-]{5,18}[0-9]$")


def validate_clean_text(_form: FlaskForm, field: StringField) -> None:
    """Reject ASCII control characters in user-supplied text fields."""
    value = field.data or ""
    if _CONTROL_CHARS_RE.search(value):
        raise ValidationError("Invalid characters detected in this field.")


def validate_email_format(_form: FlaskForm, field: StringField) -> None:
    """Normalise and strictly validate email structure."""
    raw = (field.data or "").strip()
    if len(raw) > 254:
        raise ValidationError("Email address must not exceed 254 characters.")
    if ".." in raw or not _EMAIL_RE.match(raw):
        raise ValidationError("Please enter a valid email address.")
    domain = raw.rsplit("@", 1)[1]
    tld = domain.rsplit(".", 1)[-1]
    if len(tld) < 2 or not tld.isalpha():
        raise ValidationError("Please enter a valid email address.")
    field.data = normalize_email(raw)


def validate_password_strength(form: FlaskForm, field: PasswordField) -> None:
    """Enforce strong password rules aligned with OWASP guidance."""
    password = field.data or ""
    if len(password) < 8:
        raise ValidationError("Password must be at least 8 characters long.")
    if len(password) > 128:
        raise ValidationError("Password must not exceed 128 characters.")
    if not re.search(r"[A-Z]", password):
        raise ValidationError("Password must contain at least one uppercase letter.")
    if not re.search(r"[a-z]", password):
        raise ValidationError("Password must contain at least one lowercase letter.")
    if not re.search(r"\d", password):
        raise ValidationError("Password must contain at least one digit.")
    if not re.search(r"[^A-Za-z0-9\s]", password):
        raise ValidationError("Password must contain at least one special character.")

    email_field = getattr(form, "email", None)
    if email_field and email_field.data:
        local_part = normalize_email(str(email_field.data)).split("@", 1)[0]
        if len(local_part) >= 4 and local_part in password.lower():
            raise ValidationError("Password must not contain your email username.")


def validate_phone_number(_form: FlaskForm, field: StringField) -> None:
    """Allow optional phone numbers with 7 to 15 digits."""
    value = (field.data or "").strip()
    if not value:
        field.data = ""
        return
    if not _PHONE_ALLOWED_RE.match(value):
        raise ValidationError(
            "Enter a valid phone number (digits, spaces, hyphens, optional leading +)."
        )
    digits = re.sub(r"\D", "", value)
    if not (7 <= len(digits) <= 15):
        raise ValidationError("Phone number must contain between 7 and 15 digits.")
    field.data = value


def validate_date_of_birth(_form: FlaskForm, field: DateField) -> None:
    """Ensure date of birth is realistic and not in the future."""
    dob = field.data
    if dob is None:
        return
    today = date.today()
    if dob > today:
        raise ValidationError("Date of birth cannot be in the future.")
    if dob.year < 1900:
        raise ValidationError("Please enter a valid date of birth (year 1900 or later).")


class RegistrationForm(FlaskForm):
    """User account registration form."""

    full_name = StringField(
        "Full Name",
        validators=[
            DataRequired(message="Full name is required."),
            Length(min=2, max=120, message="Full name must be between 2 and 120 characters."),
            validate_clean_text,
        ],
    )
    email = StringField(
        "Email Address",
        validators=[
            DataRequired(message="Email address is required."),
            validate_clean_text,
            validate_email_format,
        ],
    )
    password = PasswordField(
        "Password",
        validators=[
            DataRequired(message="Password is required."),
            validate_password_strength,
        ],
    )
    confirm_password = PasswordField(
        "Confirm Password",
        validators=[
            DataRequired(message="Please confirm your password."),
            EqualTo("password", message="Passwords do not match."),
        ],
    )
    accept_terms = BooleanField(
        "I accept the Terms and Conditions",
        validators=[
            DataRequired(message="You must accept the Terms and Conditions to register."),
        ],
    )
    submit = SubmitField("Create Account")


class LoginForm(FlaskForm):
    """User login form."""

    email = StringField(
        "Email Address",
        validators=[
            DataRequired(message="Email address is required."),
            validate_clean_text,
            validate_email_format,
        ],
    )
    password = PasswordField(
        "Password",
        validators=[
            DataRequired(message="Password is required."),
            Length(max=128, message="Password exceeds maximum allowed length."),
        ],
    )
    remember_me = BooleanField("Remember me on this device")
    submit = SubmitField("Sign In")


class ProfileForm(FlaskForm):
    """Authenticated taxpayer profile update form (email is read-only)."""

    full_name = StringField(
        "Full Name",
        validators=[
            DataRequired(message="Full name is required."),
            Length(min=2, max=120, message="Full name must be between 2 and 120 characters."),
            validate_clean_text,
        ],
    )
    date_of_birth = DateField(
        "Date of Birth",
        format="%Y-%m-%d",
        validators=[Optional(), validate_date_of_birth],
    )
    phone_number = StringField(
        "Phone Number (optional)",
        validators=[
            Optional(),
            Length(max=20, message="Phone number must not exceed 20 characters."),
            validate_clean_text,
            validate_phone_number,
        ],
    )
    residential_status = SelectField(
        "Residential Status",
        choices=[
            SelectChoice(value, label) for value, label in RESIDENTIAL_STATUS_CHOICES
        ],
        validators=[DataRequired(message="Please select your residential status.")],
    )
    employment_type = SelectField(
        "Employment Type",
        choices=[
            SelectChoice(value, label) for value, label in EMPLOYMENT_TYPE_CHOICES
        ],
        validators=[DataRequired(message="Please select your employment type.")],
    )
    submit = SubmitField("Save Profile")


class ChangePasswordForm(FlaskForm):
    """Authenticated password change form."""

    current_password = PasswordField(
        "Current Password",
        validators=[
            DataRequired(message="Current password is required."),
            Length(max=128),
        ],
    )
    new_password = PasswordField(
        "New Password",
        validators=[
            DataRequired(message="New password is required."),
            validate_password_strength,
        ],
    )
    confirm_new_password = PasswordField(
        "Confirm New Password",
        validators=[
            DataRequired(message="Please confirm your new password."),
            EqualTo("new_password", message="New passwords do not match."),
        ],
    )
    submit = SubmitField("Update Password")
