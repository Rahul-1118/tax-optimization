"""Read-only bridge between Phase 4/5 tax engines and the AI Tax Assistant.

The AI model NEVER calculates taxes itself — all numbers come strictly from
the deterministic Phase 4 engine and Phase 5 deduction optimisation service.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.models.user import User
from app.services.tax_optimisation_service import build_optimisation_report

_PERSONAL_INTENT_KEYWORDS = (
    "my tax",
    "my income",
    "my salary",
    "my deduction",
    "my profile",
    "my calculation",
    "my regime",
    "how much tax",
    "better for me",
    "save tax",
    "reduce my tax",
    "missing from my",
    "analyse my",
    "analyze my",
    "explain my",
    "compare my",
    "i owe",
    "i pay",
    "i claim",
    "can i claim",
)


@dataclass(frozen=True)
class VerifiedTaxContext:
    """Deterministic user tax context passed read-only to the prompt builder."""

    included: bool
    financial_year: str
    has_income_records: bool
    summary_text: str
    structured: dict[str, Any]


def needs_personal_context(question: str, explicit_include: bool = False) -> bool:
    """Return True if the question asks about the authenticated user's own tax data."""
    if explicit_include:
        return True
    lowered = (question or "").lower()
    return any(phrase in lowered for phrase in _PERSONAL_INTENT_KEYWORDS)


def build_verified_tax_context(
    user: User,
    financial_year: str,
    *,
    question: str,
    include_personal_data: bool = True,
) -> VerifiedTaxContext:
    """Build a verified, read-only FY 2025–26 summary via Phase 4 & 5 services."""
    if not needs_personal_context(question, explicit_include=include_personal_data):
        return VerifiedTaxContext(
            included=False,
            financial_year=financial_year,
            has_income_records=False,
            summary_text="",
            structured={},
        )

    report = build_optimisation_report(user, financial_year)
    comp = report.baseline
    ded = report.deduction_summary

    missing_items: list[str] = list(ded.missing_info_notes)
    if user.date_of_birth is None and not any("birth" in m.lower() for m in missing_items):
        missing_items.append("Date of birth is not set in Profile.")
    if not comp.has_income_records:
        missing_items.append(
            f"No income records are entered yet for FY {financial_year}."
        )

    structured = {
        "financial_year": comp.financial_year,
        "assessment_year": comp.assessment_year,
        "rules_version": comp.rules_version,
        "residential_status": user.residential_status_label,
        "employment_type": user.employment_type_label,
        "has_income_records": comp.has_income_records,
        "old_regime": {
            "gross_salary": str(comp.old_result.heads.gross_salary),
            "standard_deduction": str(comp.old_result.heads.standard_deduction_salary),
            "eligible_deductions": str(ded.total_eligible_old),
            "taxable_income": str(comp.old_result.total_taxable_income),
            "slab_tax": str(comp.old_result.normal_slab_tax),
            "special_rate_tax": str(comp.old_result.special_rate_tax_total),
            "rebate_87a_relief": str(comp.old_result.rebate.total_relief),
            "surcharge": str(comp.old_result.surcharge.net_surcharge),
            "cess": str(comp.old_result.cess),
            "final_tax_liability": str(comp.old_result.final_tax_liability),
        },
        "new_regime": {
            "gross_salary": str(comp.new_result.heads.gross_salary),
            "standard_deduction": str(comp.new_result.heads.standard_deduction_salary),
            "eligible_deductions": str(ded.total_eligible_new),
            "taxable_income": str(comp.new_result.total_taxable_income),
            "slab_tax": str(comp.new_result.normal_slab_tax),
            "special_rate_tax": str(comp.new_result.special_rate_tax_total),
            "rebate_87a_relief": str(comp.new_result.rebate.total_relief),
            "surcharge": str(comp.new_result.surcharge.net_surcharge),
            "cess": str(comp.new_result.cess),
            "final_tax_liability": str(comp.new_result.final_tax_liability),
        },
        "lower_tax_regime": comp.lower_tax_regime,
        "tax_difference": str(comp.tax_difference),
        "remaining_80c": str(ded.sec_80cce_remaining),
        "remaining_80d": str(ded.sec_80d_remaining),
        "warnings": list(comp.warnings),
        "unsupported_flags": list(comp.unsupported_flags),
        "missing_info": missing_items,
    }

    lines = [
        f"VERIFIED ENGINE OUTPUT (FY {comp.financial_year} / AY {comp.assessment_year}, {comp.rules_version}):",
        f"- Residential Status: {user.residential_status_label} | Employment: {user.employment_type_label}",
    ]
    if not comp.has_income_records:
        lines.append("- Income Status: No income records entered yet. Ask user to add income records before calculating tax.")
    else:
        lines.extend(
            [
                f"- Old Regime: Gross Salary ₹{comp.old_result.heads.gross_salary}, Std Ded ₹{comp.old_result.heads.standard_deduction_salary}, "
                f"Eligible Deductions ₹{ded.total_eligible_old}, Taxable Income ₹{comp.old_result.total_taxable_income}, "
                f"Special-Rate Tax ₹{comp.old_result.special_rate_tax_total}, 87A Relief ₹{comp.old_result.rebate.total_relief}, "
                f"Surcharge ₹{comp.old_result.surcharge.net_surcharge}, Cess ₹{comp.old_result.cess}, "
                f"Final Estimated Tax ₹{comp.old_result.final_tax_liability}",
                f"- New Regime (115BAC): Gross Salary ₹{comp.new_result.heads.gross_salary}, Std Ded ₹{comp.new_result.heads.standard_deduction_salary}, "
                f"Eligible Deductions ₹{ded.total_eligible_new}, Taxable Income ₹{comp.new_result.total_taxable_income}, "
                f"Special-Rate Tax ₹{comp.new_result.special_rate_tax_total}, 87A Relief ₹{comp.new_result.rebate.total_relief}, "
                f"Surcharge ₹{comp.new_result.surcharge.net_surcharge}, Cess ₹{comp.new_result.cess}, "
                f"Final Estimated Tax ₹{comp.new_result.final_tax_liability}",
                f"- Lower Estimated Regime: {comp.lower_tax_regime.upper()} (Difference: ₹{comp.tax_difference})",
                f"- Unused Deduction Headroom (Old Regime): 80C/80CCE remaining ₹{ded.sec_80cce_remaining}, 80D remaining ₹{ded.sec_80d_remaining}",
            ]
        )
    if missing_items:
        lines.append("- Missing Profile/Data: " + "; ".join(missing_items))
    if comp.warnings:
        lines.append("- Engine Warnings: " + "; ".join(comp.warnings))
    if comp.unsupported_flags:
        lines.append("- Unsupported Scenarios: " + "; ".join(comp.unsupported_flags))

    return VerifiedTaxContext(
        included=True,
        financial_year=financial_year,
        has_income_records=comp.has_income_records,
        summary_text="\n".join(lines),
        structured=structured,
    )
