"""WTForms package for request validation and CSRF-protected forms."""

from __future__ import annotations

from app.forms.auth import (
    ChangePasswordForm,
    LoginForm,
    ProfileForm,
    RegistrationForm,
)
from app.forms.income import (
    CapitalGainForm,
    HousePropertyIncomeForm,
    OtherIncomeForm,
    SalaryIncomeForm,
)

__all__ = [
    "RegistrationForm",
    "LoginForm",
    "ProfileForm",
    "ChangePasswordForm",
    "SalaryIncomeForm",
    "OtherIncomeForm",
    "HousePropertyIncomeForm",
    "CapitalGainForm",
]
