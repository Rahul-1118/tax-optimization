"""Phase 9 integrated workspace routes.

Connects all 7 top-level navigation groups strictly to real existing services
(Phases 2–7). Never fabricates financial figures, OCR results, or tax math.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import Final

from flask import Blueprint, jsonify, render_template, request
from flask_login import current_user

from app.models.tax import TaxCalculation
from app.services.ai.knowledge_service import CURATED_KNOWLEDGE_FY2526, retrieve_relevant_knowledge
from app.services.analytics_service import build_analytics_payload
from app.services.authorization import active_user_required, reject_tampered_user_id
from app.services.deduction_service import get_user_deduction_summary
from app.services.eligibility_service import LIMIT_80CCE, LIMIT_80CCD_1B
from app.services.tax_comparison_service import build_user_tax_bundle, compare_regimes_from_bundle
from app.services.tax_engine import (
    DeductionInputs,
    OtherIncomeRecordInput,
    SalaryRecordInput,
    TaxInputBundle,
    TaxpayerProfile,
)
from app.utils.financial_year import (
    DEFAULT_FINANCIAL_YEAR,
    SUPPORTED_FINANCIAL_YEARS,
    ZERO_MONEY,
    is_valid_fy,
    to_decimal,
)

workspace_bp = Blueprint("workspace", __name__)

# Statutory Indian income-tax compliance dates for FY 2025–26 / AY 2026–27
# (standard statutory schedule under Sections 211 & 139(1); verify official
# CBDT notifications for any extensions).
TAX_CALENDAR_FY2526: Final[tuple[dict[str, str], ...]] = (
    {
        "date": "2025-06-15",
        "display_date": "15 Jun 2025",
        "title": "Advance Tax — 1st Instalment (15%)",
        "section": "Section 211",
        "note": "Applicable when estimated net tax payable exceeds ₹10,000.",
    },
    {
        "date": "2025-09-15",
        "display_date": "15 Sep 2025",
        "title": "Advance Tax — 2nd Instalment (45% cumulative)",
        "section": "Section 211",
        "note": "Cumulative advance tax payable by mid-September.",
    },
    {
        "date": "2025-12-15",
        "display_date": "15 Dec 2025",
        "title": "Advance Tax — 3rd Instalment (75% cumulative)",
        "section": "Section 211",
        "note": "Cumulative advance tax payable by mid-December.",
    },
    {
        "date": "2026-03-15",
        "display_date": "15 Mar 2026",
        "title": "Advance Tax — 4th Instalment (100%)",
        "section": "Section 211",
        "note": "Final advance tax instalment for FY 2025–26.",
    },
    {
        "date": "2026-03-31",
        "display_date": "31 Mar 2026",
        "title": "End of FY 2025–26 Deduction Window",
        "section": "Chapter VI-A",
        "note": "Last day to make eligible Old Regime tax-saving investments.",
    },
    {
        "date": "2026-07-31",
        "display_date": "31 Jul 2026",
        "title": "Standard ITR Filing Due Date (Non-Audit)",
        "section": "Section 139(1)",
        "note": "Standard due date for non-audit individuals (subject to official CBDT extensions).",
    },
)


def _resolve_fy() -> str:
    requested = (request.args.get("fy") or request.form.get("fy") or "").strip()
    return requested if is_valid_fy(requested) else DEFAULT_FINANCIAL_YEAR


def _compute_readiness_score(user, analytics: dict, has_saved_calc: bool) -> dict:
    """Deterministic readiness score (0–100) derived strictly from actual profile/records."""
    checks = [
        ("Date of birth added", user.date_of_birth is not None, 20),
        ("Residential status set", bool(user.residential_status), 15),
        ("Income records entered", bool(analytics["has_income_records"]), 30),
        ("Deductions reviewed", bool(analytics["deduction_analytics"]["has_data"]), 20),
        ("Tax calculation saved", has_saved_calc, 15),
    ]
    score = sum(points for _, ok, points in checks if ok)
    return {"score": score, "checks": checks}


@workspace_bp.route("/dashboard", methods=["GET"])
@active_user_required
def dashboard():
    """Unified FinTech SaaS Dashboard using live Phase 2–7 backend data."""
    reject_tampered_user_id(request.args.get("user_id"))
    fy = _resolve_fy()
    analytics = build_analytics_payload(current_user, fy)
    saved_calcs = (
        TaxCalculation.query.filter_by(user_id=current_user.id, financial_year=fy)
        .order_by(TaxCalculation.created_at.desc())
        .all()
    )
    readiness = _compute_readiness_score(current_user, analytics, bool(saved_calcs))

    return render_template(
        "dashboard.html",
        analytics=analytics,
        readiness=readiness,
        deadlines=TAX_CALENDAR_FY2526[:4],
        selected_fy=fy,
        financial_years=SUPPORTED_FINANCIAL_YEARS,
        saved_calc_count=len(saved_calcs),
    )


# ---------------------------------------------------------------------------
# Tax Planning: What-If Simulator & Future Planning (Deterministic Phase 4!)
# ---------------------------------------------------------------------------


@workspace_bp.route("/tax/simulator", methods=["GET"])
@active_user_required
def tax_simulator():
    """Interactive non-mutating What-If Tax Simulator UI."""
    reject_tampered_user_id(request.args.get("user_id"))
    fy = _resolve_fy()
    _, ded_summary = get_user_deduction_summary(current_user, fy)
    base_bundle, _, has_income = build_user_tax_bundle(current_user, fy)
    baseline = compare_regimes_from_bundle(
        base_bundle,
        has_income_records=has_income,
        new_regime_deductions=ded_summary.new_inputs,
    )
    return render_template(
        "tax/simulator.html",
        baseline=baseline,
        ded_summary=ded_summary,
        selected_fy=fy,
    )


@workspace_bp.route("/tax/api/simulate", methods=["POST"])
@active_user_required
def api_simulate_tax():
    """Evaluate a temporary scenario via the Phase 4 engine (never saves to DB)."""
    payload = request.get_json(silent=True) or {}
    fy = str(payload.get("financial_year") or DEFAULT_FINANCIAL_YEAR).strip()
    if not is_valid_fy(fy):
        fy = DEFAULT_FINANCIAL_YEAR

    def _safe_dec(key: str) -> Decimal:
        val = to_decimal(payload.get(key))
        return max(val, ZERO_MONEY)

    delta_salary = to_decimal(payload.get("delta_salary"))
    extra_other = _safe_dec("extra_other_income")
    extra_80c = _safe_dec("extra_80c")
    extra_80d = _safe_dec("extra_80d")
    extra_80ccd_1b = _safe_dec("extra_80ccd_1b")
    extra_80ccd_2 = _safe_dec("extra_80ccd_2")
    extra_hra = _safe_dec("extra_hra")

    _, ded_summary = get_user_deduction_summary(current_user, fy)
    base_bundle, _, has_income = build_user_tax_bundle(
        current_user, fy, deductions=ded_summary.old_inputs
    )

    # Apply temporary salary/other delta cleanly in memory ONLY
    base_gross = sum((s.gross_salary for s in base_bundle.salaries), ZERO_MONEY)
    adjusted_salary = max(to_decimal(base_gross + delta_salary), ZERO_MONEY)
    new_salaries = (SalaryRecordInput(gross_salary=adjusted_salary),) if adjusted_salary > ZERO_MONEY else ()
    new_others = (
        base_bundle.other_incomes + (OtherIncomeRecordInput("other", extra_other, "Scenario Other"),)
        if extra_other > ZERO_MONEY
        else base_bundle.other_incomes
    )

    sc_old_ded = DeductionInputs(
        sec_80c=to_decimal(min(ded_summary.old_inputs.sec_80c + extra_80c, LIMIT_80CCE)),
        sec_80d=to_decimal(
            min(
                ded_summary.old_inputs.sec_80d + extra_80d,
                ded_summary.sec_80d_self_limit + ded_summary.sec_80d_parents_limit,
            )
        ),
        sec_80ccd_1b=to_decimal(
            min(ded_summary.old_inputs.sec_80ccd_1b + extra_80ccd_1b, LIMIT_80CCD_1B)
        ),
        sec_80ccd_2=to_decimal(ded_summary.old_inputs.sec_80ccd_2 + extra_80ccd_2),
        sec_80e=ded_summary.old_inputs.sec_80e,
        sec_80g=ded_summary.old_inputs.sec_80g,
        sec_80tta_80ttb=ded_summary.old_inputs.sec_80tta_80ttb,
        hra_exemption=to_decimal(ded_summary.old_inputs.hra_exemption + extra_hra),
        other_deductions=ded_summary.old_inputs.other_deductions,
    )
    sc_new_ded = DeductionInputs(
        sec_80ccd_2=to_decimal(ded_summary.new_inputs.sec_80ccd_2 + extra_80ccd_2),
    )

    scenario_bundle = replace(
        base_bundle,
        salaries=new_salaries,
        other_incomes=new_others,
        deductions=sc_old_ded,
    )
    comp = compare_regimes_from_bundle(
        scenario_bundle,
        has_income_records=has_income or adjusted_salary > 0 or extra_other > 0,
        new_regime_deductions=sc_new_ded,
    )

    return jsonify(
        {
            "ok": True,
            "temporary": True,
            "old_taxable_income": str(comp.old_result.total_taxable_income),
            "new_taxable_income": str(comp.new_result.total_taxable_income),
            "old_tax_liability": str(comp.old_result.final_tax_liability),
            "new_tax_liability": str(comp.new_result.final_tax_liability),
            "lower_tax_regime": comp.lower_tax_regime,
            "tax_difference": str(comp.tax_difference),
            "explanation": comp.explanation,
        }
    )


@workspace_bp.route("/tax/future-planning", methods=["GET", "POST"])
@active_user_required
def future_planning():
    """Future tax estimate UI (strictly separated from verified current FY data)."""
    reject_tampered_user_id(request.args.get("user_id"))
    projection = None
    inputs = {
        "expected_salary": "1500000",
        "expected_other": "0",
        "expected_80c": "0",
        "expected_80d": "0",
        "expected_80ccd_2": "0",
    }

    if request.method == "POST":
        inputs = {
            "expected_salary": (request.form.get("expected_salary") or "0").strip(),
            "expected_other": (request.form.get("expected_other") or "0").strip(),
            "expected_80c": (request.form.get("expected_80c") or "0").strip(),
            "expected_80d": (request.form.get("expected_80d") or "0").strip(),
            "expected_80ccd_2": (request.form.get("expected_80ccd_2") or "0").strip(),
        }
        profile = TaxpayerProfile(
            full_name=current_user.full_name,
            date_of_birth=current_user.date_of_birth,
            residential_status=current_user.residential_status,
            employment_type=current_user.employment_type,
            financial_year="2025-26",
        )
        old_ded = DeductionInputs(
            sec_80c=min(max(to_decimal(inputs["expected_80c"]), ZERO_MONEY), LIMIT_80CCE),
            sec_80d=max(to_decimal(inputs["expected_80d"]), ZERO_MONEY),
            sec_80ccd_2=max(to_decimal(inputs["expected_80ccd_2"]), ZERO_MONEY),
        )
        new_ded = DeductionInputs(
            sec_80ccd_2=max(to_decimal(inputs["expected_80ccd_2"]), ZERO_MONEY),
        )
        sal = max(to_decimal(inputs["expected_salary"]), ZERO_MONEY)
        oth = max(to_decimal(inputs["expected_other"]), ZERO_MONEY)
        bundle = TaxInputBundle(
            profile=profile,
            salaries=(SalaryRecordInput(gross_salary=sal),) if sal > 0 else (),
            other_incomes=(OtherIncomeRecordInput("other", oth, "Projected Other"),) if oth > 0 else (),
            deductions=old_ded,
        )
        projection = compare_regimes_from_bundle(bundle, new_regime_deductions=new_ded)

    return render_template(
        "tax/future_planning.html",
        projection=projection,
        inputs=inputs,
    )


# ---------------------------------------------------------------------------
# Integration-Ready AI Document Scanner UI (OCR backend NOT yet implemented)
# ---------------------------------------------------------------------------


@workspace_bp.route("/documents/scanner", methods=["GET"])
@active_user_required
def document_scanner():
    """Clearly labelled integration-ready OCR scanner UI (no fake OCR output)."""
    return render_template("documents/scanner.html")


# ---------------------------------------------------------------------------
# Tax Resources: Official Reference Centre & Tax Calendar
# ---------------------------------------------------------------------------


@workspace_bp.route("/resources/reference", methods=["GET"])
@active_user_required
def tax_reference():
    """Searchable Official Tax Law Reference Centre backed by Phase 6 knowledge."""
    query = (request.args.get("q") or "").strip()
    entries = (
        retrieve_relevant_knowledge(query, max_items=12)
        if query
        else list(CURATED_KNOWLEDGE_FY2526)
    )
    return render_template(
        "resources/reference.html",
        entries=entries,
        query=query,
    )


@workspace_bp.route("/resources/calendar", methods=["GET"])
@active_user_required
def tax_calendar():
    """FY 2025–26 / AY 2026–27 compliance calendar (in-app reference only)."""
    return render_template(
        "resources/calendar.html",
        deadlines=TAX_CALENDAR_FY2526,
        today_iso=date.today().isoformat(),
    )


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


@workspace_bp.route("/settings/", methods=["GET"])
@active_user_required
def settings():
    """Unified Settings hub (Account, Preferences, Notifications, Security)."""
    return render_template(
        "settings/index.html",
        financial_years=SUPPORTED_FINANCIAL_YEARS,
        default_fy=DEFAULT_FINANCIAL_YEAR,
    )
