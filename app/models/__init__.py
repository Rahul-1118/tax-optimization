"""Database models package."""

from __future__ import annotations

from app.models.chat import ChatConversation, ChatMessage, ChatMessageFeedback
from app.models.library import ResourceBookmark, ResourceViewHistory, TaxResource
from app.models.deduction import (
    DEDUCTION_CATEGORY_CHOICES,
    DEDUCTION_SECTION_CHOICES,
    VALID_DEDUCTION_CATEGORIES,
    VALID_DEDUCTION_SECTIONS,
    Deduction,
)
from app.models.income import (
    ASSET_CATEGORY_CHOICES,
    CAPITAL_GAIN_TYPE_CHOICES,
    OTHER_INCOME_CATEGORY_CHOICES,
    PROPERTY_TYPE_CHOICES,
    PROPERTY_USAGE_CHOICES,
    SALARY_FREQUENCY_CHOICES,
    CapitalGain,
    HousePropertyIncome,
    OtherIncome,
    SalaryIncome,
)
from app.models.report import GeneratedReport
from app.models.tax import TaxCalculation
from app.models.user import (
    EMPLOYMENT_TYPE_CHOICES,
    RESIDENTIAL_STATUS_CHOICES,
    VALID_EMPLOYMENT_TYPES,
    VALID_RESIDENTIAL_STATUSES,
    User,
    normalize_email,
)

__all__ = [
    "User",
    "RESIDENTIAL_STATUS_CHOICES",
    "EMPLOYMENT_TYPE_CHOICES",
    "VALID_RESIDENTIAL_STATUSES",
    "VALID_EMPLOYMENT_TYPES",
    "normalize_email",
    "SalaryIncome",
    "OtherIncome",
    "HousePropertyIncome",
    "CapitalGain",
    "SALARY_FREQUENCY_CHOICES",
    "OTHER_INCOME_CATEGORY_CHOICES",
    "PROPERTY_TYPE_CHOICES",
    "PROPERTY_USAGE_CHOICES",
    "CAPITAL_GAIN_TYPE_CHOICES",
    "ASSET_CATEGORY_CHOICES",
    "TaxCalculation",
    "Deduction",
    "DEDUCTION_SECTION_CHOICES",
    "DEDUCTION_CATEGORY_CHOICES",
    "VALID_DEDUCTION_SECTIONS",
    "VALID_DEDUCTION_CATEGORIES",
    "ChatConversation",
    "ChatMessage",
    "ChatMessageFeedback",
    "TaxResource",
    "ResourceBookmark",
    "ResourceViewHistory",
    "GeneratedReport",
]
