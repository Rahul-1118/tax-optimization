"""Authenticated Deduction Management & Tax Optimisation routes (Phase 5)."""

from __future__ import annotations

from datetime import date

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user

from app.forms.deduction import DeductionForm, ScenarioForm
from app.models.deduction import DEDUCTION_SECTION_CHOICES
from app.services.authorization import active_user_required, reject_tampered_user_id
from app.services.deduction_service import (
    DeductionServiceError,
    DuplicateDeductionError,
    create_deduction,
    delete_deduction,
    get_deduction_for_user,
    get_user_deduction_summary,
    update_deduction,
)
from app.services.tax_optimisation_service import build_optimisation_report
from app.utils.financial_year import (
    DEFAULT_FINANCIAL_YEAR,
    SUPPORTED_FINANCIAL_YEARS,
    is_valid_fy,
    to_decimal,
)

deduction_bp = Blueprint("deductions", __name__, url_prefix="/deductions")


def _resolve_fy() -> str:
    requested = (request.args.get("fy") or request.form.get("fy") or "").strip()
    return requested if is_valid_fy(requested) else DEFAULT_FINANCIAL_YEAR


@deduction_bp.route("/", methods=["GET"])
@active_user_required
def overview():
    """Deduction Overview dashboard showing claimed, eligible, and remaining limits."""
    reject_tampered_user_id(request.args.get("user_id"))
    fy = _resolve_fy()
    section_filter = (request.args.get("section") or "all").strip()
    records, summary = get_user_deduction_summary(current_user, fy)

    if section_filter != "all":
        filtered_records = [r for r in records if r.section == section_filter]
    else:
        filtered_records = records

    return render_template(
        "deductions/overview.html",
        summary=summary,
        records=filtered_records,
        section_filter=section_filter,
        section_choices=DEDUCTION_SECTION_CHOICES,
        selected_fy=fy,
        financial_years=SUPPORTED_FINANCIAL_YEARS,
    )


@deduction_bp.route("/add", methods=["GET", "POST"])
@active_user_required
def add_deduction():
    """Add a new deduction entry with backend eligibility calculation."""
    reject_tampered_user_id(request.args.get("user_id"))
    if request.method == "POST":
        reject_tampered_user_id(request.form.get("user_id"))

    fy = _resolve_fy()
    form = DeductionForm()
    if request.method == "GET":
        form.financial_year.data = fy

    if form.validate_on_submit():
        try:
            record, warnings = create_deduction(current_user, form)
        except DuplicateDeductionError as exc:
            flash(str(exc), "error")
            return render_template("deductions/add_deduction.html", form=form, selected_fy=fy), 409
        except DeductionServiceError as exc:
            flash(str(exc), "error")
            return render_template("deductions/add_deduction.html", form=form, selected_fy=fy), 500

        for w in warnings:
            flash(w, "warning")
        flash("Deduction entry saved and eligibility verified on the server.", "success")
        return redirect(url_for("deductions.deduction_details", deduction_id=record.id))

    status_code = 400 if request.method == "POST" else 200
    return (
        render_template("deductions/add_deduction.html", form=form, selected_fy=fy),
        status_code,
    )


@deduction_bp.route("/<int:deduction_id>", methods=["GET"])
@active_user_required
def deduction_details(deduction_id: int):
    """View details of a single user-owned deduction entry."""
    record = get_deduction_for_user(deduction_id, current_user.id)
    metadata = record.get_metadata()
    return render_template(
        "deductions/deduction_details.html",
        record=record,
        metadata=metadata,
    )


@deduction_bp.route("/<int:deduction_id>/edit", methods=["GET", "POST"])
@active_user_required
def edit_deduction(deduction_id: int):
    """Edit an existing user-owned deduction entry."""
    if request.method == "POST":
        reject_tampered_user_id(request.form.get("user_id"))

    record = get_deduction_for_user(deduction_id, current_user.id)
    form = DeductionForm(obj=record)
    if request.method == "GET":
        meta = record.get_metadata()
        if meta.get("insured_age_group"):
            form.insured_age_group.data = meta["insured_age_group"]
        if meta.get("employer_sector"):
            form.employer_sector.data = meta["employer_sector"]
        if meta.get("payment_mode"):
            form.payment_mode.data = meta["payment_mode"]
        if meta.get("city_type"):
            form.city_type.data = meta["city_type"]
        if meta.get("loan_start_date"):
            try:
                form.loan_start_date.data = date.fromisoformat(meta["loan_start_date"])
            except ValueError:
                pass
        form.disability_certified.data = bool(meta.get("disability_certified"))
        form.basic_plus_da.data = to_decimal(meta.get("basic_plus_da"))
        form.hra_received.data = to_decimal(meta.get("hra_received"))
        form.rent_paid.data = to_decimal(meta.get("rent_paid"))

    if form.validate_on_submit():
        try:
            updated, warnings = update_deduction(record, current_user, form)
        except DuplicateDeductionError as exc:
            flash(str(exc), "error")
            return render_template("deductions/edit_deduction.html", form=form, record=record), 409
        except DeductionServiceError as exc:
            flash(str(exc), "error")
            return render_template("deductions/edit_deduction.html", form=form, record=record), 500

        for w in warnings:
            flash(w, "warning")
        flash("Deduction updated successfully.", "success")
        return redirect(url_for("deductions.deduction_details", deduction_id=updated.id))

    status_code = 400 if request.method == "POST" else 200
    return (
        render_template("deductions/edit_deduction.html", form=form, record=record),
        status_code,
    )


@deduction_bp.route("/<int:deduction_id>/delete", methods=["POST"])
@active_user_required
def delete_deduction_route(deduction_id: int):
    """Safely delete a user-owned deduction entry (POST + CSRF protected)."""
    record = get_deduction_for_user(deduction_id, current_user.id)
    fy = record.financial_year
    try:
        delete_deduction(record, current_user.id)
    except DeductionServiceError as exc:
        flash(str(exc), "error")
        return redirect(url_for("deductions.deduction_details", deduction_id=deduction_id))

    flash("Deduction record deleted.", "info")
    return redirect(url_for("deductions.overview", fy=fy))


@deduction_bp.route("/optimisation", methods=["GET", "POST"])
@active_user_required
def optimisation():
    """Tax Optimisation insights and temporary non-mutating scenario comparison."""
    reject_tampered_user_id(request.args.get("user_id"))
    fy = _resolve_fy()
    form = ScenarioForm()

    if form.validate_on_submit():
        report = build_optimisation_report(
            current_user,
            fy,
            extra_80c=to_decimal(form.extra_80c.data),
            extra_80d=to_decimal(form.extra_80d.data),
            extra_80ccd_1b=to_decimal(form.extra_80ccd_1b.data),
            extra_80ccd_2=to_decimal(form.extra_80ccd_2.data),
            extra_hra=to_decimal(form.extra_hra.data),
            extra_other=to_decimal(form.extra_other.data),
        )
    else:
        report = build_optimisation_report(current_user, fy)

    return render_template(
        "deductions/optimisation.html",
        report=report,
        form=form,
        selected_fy=fy,
        financial_years=SUPPORTED_FINANCIAL_YEARS,
    )
