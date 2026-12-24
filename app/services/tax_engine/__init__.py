"""Indian Income Tax Calculation Engine package (FY 2025–26 / AY 2026–27)."""

from __future__ import annotations

from app.services.tax_engine.calculator import RegimeTaxResult, calculate_regime_tax
from app.services.tax_engine.cess_calculator import calculate_cess
from app.services.tax_engine.rebate_calculator import RebateResult, calculate_rebate_87a
from app.services.tax_engine.rounding import round_paise, round_to_nearest_ten
from app.services.tax_engine.slab_calculator import SlabLineItem, SlabTaxResult, calculate_slab_tax
from app.services.tax_engine.surcharge_calculator import SurchargeResult, calculate_surcharge
from app.services.tax_engine.tax_rules import (
    FY_2025_26_RULES,
    FinancialYearTaxRules,
    UnsupportedFinancialYearError,
    get_tax_rules,
)
from app.services.tax_engine.validators import (
    CapitalGainRecordInput,
    DeductionInputs,
    HousePropertyRecordInput,
    OtherIncomeRecordInput,
    SalaryRecordInput,
    TaxInputBundle,
    TaxValidationError,
    TaxpayerProfile,
    determine_age_category,
    determine_age_on_fy_end,
)

__all__ = [
    "FY_2025_26_RULES",
    "FinancialYearTaxRules",
    "UnsupportedFinancialYearError",
    "get_tax_rules",
    "RegimeTaxResult",
    "calculate_regime_tax",
    "RebateResult",
    "calculate_rebate_87a",
    "SurchargeResult",
    "calculate_surcharge",
    "calculate_cess",
    "SlabLineItem",
    "SlabTaxResult",
    "calculate_slab_tax",
    "round_paise",
    "round_to_nearest_ten",
    "TaxpayerProfile",
    "DeductionInputs",
    "SalaryRecordInput",
    "OtherIncomeRecordInput",
    "HousePropertyRecordInput",
    "CapitalGainRecordInput",
    "TaxInputBundle",
    "TaxValidationError",
    "determine_age_on_fy_end",
    "determine_age_category",
]
