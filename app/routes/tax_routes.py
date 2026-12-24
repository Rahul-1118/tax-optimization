"""Routes for the FY 2025–26 Indian Income Tax Calculation Engine (Phase 4)."""

from __future__ import annotations

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user

from app.extensions import db
from app.models.tax import TaxCalculation
from app.services.authorization import active_user_required, reject_tampered_user_id
from app.services.deduction_service import get_user_deduction_summary
from app.services.tax_comparison_service import (
    TaxComparisonError,
    build_user_tax_bundle,
    compare_regimes_from_bundle,
    get_calculation_for_user,
    save_tax_calculation,
)
from app.services.tax_engine import (
    FY_2025_26_RULES,
    TaxValidationError,
    UnsupportedFinancialYearError,
)
from app.utils.financial_year import DEFAULT_FINANCIAL_YEAR, is_valid_fy

tax_bp = Blueprint("tax", __name__, url_prefix="/tax")

SUPPORTED_CALC_FYS = ("2025-26",)


def _resolve_calc_fy() -> str:
    requested = (request.args.get("fy") or request.form.get("fy") or "").strip()
    if is_valid_fy(requested):
        return requested
    return DEFAULT_FINANCIAL_YEAR


@tax_bp.route("/", methods=["GET", "POST"])
@active_user_required
def calculator():
    """Render the Tax Calculator and run Old vs New Regime calculation."""
    reject_tampered_user_id(request.args.get("user_id"))
    if request.method == "POST":
        reject_tampered_user_id(request.form.get("user_id"))

    fy = _resolve_calc_fy()
    if fy not in SUPPORTED_CALC_FYS:
        flash(
            f"Tax calculation rules for FY {fy} are not implemented yet. "
            "Showing FY 2025–26 (AY 2026–27).",
            "warning",
        )
        fy = DEFAULT_FINANCIAL_YEAR

    _, ded_summary = get_user_deduction_summary(current_user, fy)
    bundle, fingerprint, has_income = build_user_tax_bundle(current_user, fy)
    comparison = compare_regimes_from_bundle(
        bundle,
        source_fingerprint=fingerprint,
        has_income_records=has_income,
        new_regime_deductions=ded_summary.new_inputs,
    )

    if request.method == "POST":
        selected_regime = (request.form.get("regime") or "both").strip().lower()
        if selected_regime not in ("both", "old", "new"):
            selected_regime = "both"

        if not has_income:
            flash(
                "No income records were found for this financial year. "
                "Please add income records before saving a tax calculation.",
                "warning",
            )
            return redirect(url_for("income.overview", fy=fy))

        try:
            saved = save_tax_calculation(
                user_id=current_user.id,
                comparison=comparison,
                selected_regime=selected_regime,
            )
        except (TaxComparisonError, TaxValidationError, UnsupportedFinancialYearError) as exc:
            flash(str(exc), "error")
            return (
                render_template(
                    "tax/calculator.html",
                    comparison=comparison,
                    rules=FY_2025_26_RULES,
                    selected_fy=fy,
                    supported_fys=SUPPORTED_CALC_FYS,
                ),
                400,
            )

        flash(
            "Tax calculation completed and saved to your history.",
            "success",
        )
        return redirect(url_for("tax.tax_details", calc_id=saved.id))

    latest_saved = (
        TaxCalculation.query.filter_by(user_id=current_user.id, financial_year=fy)
        .order_by(TaxCalculation.created_at.desc())
        .first()
    )
    is_outdated = bool(
        latest_saved and latest_saved.source_fingerprint != fingerprint
    )

    return render_template(
        "tax/calculator.html",
        comparison=comparison,
        rules=FY_2025_26_RULES,
        selected_fy=fy,
        supported_fys=SUPPORTED_CALC_FYS,
        latest_saved=latest_saved,
        is_outdated=is_outdated,
    )


@tax_bp.route("/comparison", methods=["GET"])
@active_user_required
def comparison_view():
    """Side-by-side live Old vs New Regime comparison page."""
    reject_tampered_user_id(request.args.get("user_id"))
    fy = _resolve_calc_fy()
    if fy not in SUPPORTED_CALC_FYS:
        flash(
            f"Tax rules for FY {fy} are not implemented yet. Showing FY 2025–26.",
            "warning",
        )
        fy = DEFAULT_FINANCIAL_YEAR

    _, ded_summary = get_user_deduction_summary(current_user, fy)
    bundle, fingerprint, has_income = build_user_tax_bundle(current_user, fy)
    comparison = compare_regimes_from_bundle(
        bundle,
        source_fingerprint=fingerprint,
        has_income_records=has_income,
        new_regime_deductions=ded_summary.new_inputs,
    )
    return render_template(
        "tax/comparison.html",
        comparison=comparison,
        rules=FY_2025_26_RULES,
        selected_fy=fy,
    )


@tax_bp.route("/history", methods=["GET"])
@active_user_required
def history():
    """List all saved tax calculation snapshots belonging to the authenticated user."""
    reject_tampered_user_id(request.args.get("user_id"))
    calculations = (
        TaxCalculation.query.filter_by(user_id=current_user.id)
        .order_by(TaxCalculation.created_at.desc())
        .all()
    )

    # Compute current fingerprints per FY to flag outdated snapshots honestly.
    current_fingerprints: dict[str, str] = {}
    for fy in {c.financial_year for c in calculations}:
        _, fp, _ = build_user_tax_bundle(current_user, fy)
        current_fingerprints[fy] = fp

    return render_template(
        "tax/history.html",
        calculations=calculations,
        current_fingerprints=current_fingerprints,
    )


@tax_bp.route("/results/<int:calc_id>", methods=["GET"])
@active_user_required
def tax_details(calc_id: int):
    """View step-by-step details of a saved tax calculation snapshot."""
    calc = get_calculation_for_user(calc_id, current_user.id)
    breakdown = calc.load_breakdown()
    _, current_fp, _ = build_user_tax_bundle(current_user, calc.financial_year)
    is_outdated = calc.source_fingerprint != current_fp

    return render_template(
        "tax/tax_details.html",
        calc=calc,
        breakdown=breakdown,
        is_outdated=is_outdated,
    )


@tax_bp.route("/results/<int:calc_id>/delete", methods=["POST"])
@active_user_required
def delete_calculation(calc_id: int):
    """Delete a saved calculation snapshot safely (POST + CSRF protected)."""
    calc = get_calculation_for_user(calc_id, current_user.id)
    db.session.delete(calc)
    db.session.commit()
    flash("Saved tax calculation removed from history.", "info")
    return redirect(url_for("tax.history"))
