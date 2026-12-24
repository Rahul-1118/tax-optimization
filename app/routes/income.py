"""Authenticated Income Management & CRUD routes (Phase 3)."""

from __future__ import annotations

from typing import Any

from flask import (
    Blueprint,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user

from app.forms.income import (
    CapitalGainForm,
    HousePropertyIncomeForm,
    OtherIncomeForm,
    SalaryIncomeForm,
)
from app.models.income import (
    CapitalGain,
    HousePropertyIncome,
    OtherIncome,
    SalaryIncome,
)
from app.services.authorization import active_user_required, reject_tampered_user_id
from app.services.income_service import (
    RECORD_TYPE_LABELS,
    IncomeServiceError,
    build_income_overview,
    create_capital_gain,
    create_house_property,
    create_other_income,
    create_salary,
    delete_income_record,
    get_record_for_user,
    update_capital_gain,
    update_house_property,
    update_other_income,
    update_salary,
)
from app.utils.financial_year import (
    DEFAULT_FINANCIAL_YEAR,
    SUPPORTED_FINANCIAL_YEARS,
    is_valid_fy,
)

income_bp = Blueprint("income", __name__, url_prefix="/income")

_VALID_CATEGORY_FILTERS = ("all", "salary", "other", "house_property", "capital_gains")


def _resolve_fy() -> str:
    requested = (request.args.get("fy") or "").strip()
    if is_valid_fy(requested):
        return requested
    return DEFAULT_FINANCIAL_YEAR


def _resolve_category_filter() -> str:
    requested = (request.args.get("category") or "all").strip().lower()
    if requested in _VALID_CATEGORY_FILTERS:
        return requested
    return "all"


def _form_class_for(record_type: str) -> type[Any]:
    return {
        "salary": SalaryIncomeForm,
        "other": OtherIncomeForm,
        "house_property": HousePropertyIncomeForm,
        "capital_gains": CapitalGainForm,
    }[record_type]


@income_bp.route("/", methods=["GET"])
@active_user_required
def overview():
    """Render the Income Overview dashboard for the selected financial year."""
    reject_tampered_user_id(request.args.get("user_id"))
    fy = _resolve_fy()
    category_filter = _resolve_category_filter()
    summary = build_income_overview(
        user_id=current_user.id,
        financial_year=fy,
        category_filter=category_filter,
    )
    return render_template(
        "income/overview.html",
        summary=summary,
        selected_fy=fy,
        category_filter=category_filter,
        financial_years=SUPPORTED_FINANCIAL_YEARS,
    )


@income_bp.route("/salary", methods=["GET", "POST"])
@active_user_required
def salary():
    """List and add Salary Income records."""
    reject_tampered_user_id(request.args.get("user_id"))
    if request.method == "POST":
        reject_tampered_user_id(request.form.get("user_id"))

    fy = _resolve_fy()
    form = SalaryIncomeForm()
    if request.method == "GET":
        form.financial_year.data = fy

    if form.validate_on_submit():
        try:
            record = create_salary(current_user.id, form)
        except IncomeServiceError as exc:
            flash(str(exc), "error")
            return (
                render_template(
                    "income/salary.html",
                    form=form,
                    records=SalaryIncome.query.filter_by(
                        user_id=current_user.id, financial_year=fy
                    )
                    .order_by(SalaryIncome.updated_at.desc())
                    .all(),
                    selected_fy=fy,
                    financial_years=SUPPORTED_FINANCIAL_YEARS,
                ),
                500,
            )
        flash("Salary record saved successfully.", "success")
        return redirect(url_for("income.salary", fy=record.financial_year))

    records = (
        SalaryIncome.query.filter_by(user_id=current_user.id, financial_year=fy)
        .order_by(SalaryIncome.updated_at.desc())
        .all()
    )
    status_code = 400 if request.method == "POST" else 200
    return (
        render_template(
            "income/salary.html",
            form=form,
            records=records,
            selected_fy=fy,
            financial_years=SUPPORTED_FINANCIAL_YEARS,
        ),
        status_code,
    )


@income_bp.route("/other", methods=["GET", "POST"])
@active_user_required
def other():
    """List and add Other Income records."""
    reject_tampered_user_id(request.args.get("user_id"))
    if request.method == "POST":
        reject_tampered_user_id(request.form.get("user_id"))

    fy = _resolve_fy()
    form = OtherIncomeForm()
    if request.method == "GET":
        form.financial_year.data = fy

    if form.validate_on_submit():
        try:
            record = create_other_income(current_user.id, form)
        except IncomeServiceError as exc:
            flash(str(exc), "error")
            return (
                render_template(
                    "income/other.html",
                    form=form,
                    records=OtherIncome.query.filter_by(
                        user_id=current_user.id, financial_year=fy
                    )
                    .order_by(OtherIncome.updated_at.desc())
                    .all(),
                    selected_fy=fy,
                    financial_years=SUPPORTED_FINANCIAL_YEARS,
                ),
                500,
            )
        flash("Other income entry saved successfully.", "success")
        return redirect(url_for("income.other", fy=record.financial_year))

    records = (
        OtherIncome.query.filter_by(user_id=current_user.id, financial_year=fy)
        .order_by(OtherIncome.updated_at.desc())
        .all()
    )
    status_code = 400 if request.method == "POST" else 200
    return (
        render_template(
            "income/other.html",
            form=form,
            records=records,
            selected_fy=fy,
            financial_years=SUPPORTED_FINANCIAL_YEARS,
        ),
        status_code,
    )


@income_bp.route("/house-property", methods=["GET", "POST"])
@active_user_required
def house_property():
    """List and add House Property / Rental Income records."""
    reject_tampered_user_id(request.args.get("user_id"))
    if request.method == "POST":
        reject_tampered_user_id(request.form.get("user_id"))

    fy = _resolve_fy()
    form = HousePropertyIncomeForm()
    if request.method == "GET":
        form.financial_year.data = fy

    if form.validate_on_submit():
        try:
            record = create_house_property(current_user.id, form)
        except IncomeServiceError as exc:
            flash(str(exc), "error")
            return (
                render_template(
                    "income/house_property.html",
                    form=form,
                    records=HousePropertyIncome.query.filter_by(
                        user_id=current_user.id, financial_year=fy
                    )
                    .order_by(HousePropertyIncome.updated_at.desc())
                    .all(),
                    selected_fy=fy,
                    financial_years=SUPPORTED_FINANCIAL_YEARS,
                ),
                500,
            )
        flash("House property record saved successfully.", "success")
        return redirect(url_for("income.house_property", fy=record.financial_year))

    records = (
        HousePropertyIncome.query.filter_by(user_id=current_user.id, financial_year=fy)
        .order_by(HousePropertyIncome.updated_at.desc())
        .all()
    )
    status_code = 400 if request.method == "POST" else 200
    return (
        render_template(
            "income/house_property.html",
            form=form,
            records=records,
            selected_fy=fy,
            financial_years=SUPPORTED_FINANCIAL_YEARS,
        ),
        status_code,
    )


@income_bp.route("/capital-gains", methods=["GET", "POST"])
@active_user_required
def capital_gains():
    """List and add Capital Gains disposal records."""
    reject_tampered_user_id(request.args.get("user_id"))
    if request.method == "POST":
        reject_tampered_user_id(request.form.get("user_id"))

    fy = _resolve_fy()
    form = CapitalGainForm()
    if request.method == "GET":
        form.financial_year.data = fy

    if form.validate_on_submit():
        try:
            record = create_capital_gain(current_user.id, form)
        except IncomeServiceError as exc:
            flash(str(exc), "error")
            return (
                render_template(
                    "income/capital_gains.html",
                    form=form,
                    records=CapitalGain.query.filter_by(
                        user_id=current_user.id, financial_year=fy
                    )
                    .order_by(CapitalGain.updated_at.desc())
                    .all(),
                    selected_fy=fy,
                    financial_years=SUPPORTED_FINANCIAL_YEARS,
                ),
                500,
            )
        flash("Capital gain record saved successfully.", "success")
        return redirect(url_for("income.capital_gains", fy=record.financial_year))

    records = (
        CapitalGain.query.filter_by(user_id=current_user.id, financial_year=fy)
        .order_by(CapitalGain.updated_at.desc())
        .all()
    )
    status_code = 400 if request.method == "POST" else 200
    return (
        render_template(
            "income/capital_gains.html",
            form=form,
            records=records,
            selected_fy=fy,
            financial_years=SUPPORTED_FINANCIAL_YEARS,
        ),
        status_code,
    )


@income_bp.route("/records/<string:record_type>/<int:record_id>", methods=["GET"])
@active_user_required
def record_detail(record_type: str, record_id: int):
    """View details of a single user-owned income record."""
    record = get_record_for_user(record_type, record_id, current_user.id)
    return render_template(
        "income/detail.html",
        record=record,
        record_type=record_type,
        record_type_label=RECORD_TYPE_LABELS[record_type],
    )


@income_bp.route(
    "/records/<string:record_type>/<int:record_id>/edit", methods=["GET", "POST"]
)
@active_user_required
def edit_record(record_type: str, record_id: int):
    """Edit an existing user-owned income record."""
    if request.method == "POST":
        reject_tampered_user_id(request.form.get("user_id"))

    record = get_record_for_user(record_type, record_id, current_user.id)
    form_class = _form_class_for(record_type)
    form = form_class(obj=record)

    if form.validate_on_submit():
        try:
            if record_type == "salary":
                update_salary(record, form)
            elif record_type == "other":
                update_other_income(record, form)
            elif record_type == "house_property":
                update_house_property(record, form)
            elif record_type == "capital_gains":
                update_capital_gain(record, form)
        except IncomeServiceError as exc:
            flash(str(exc), "error")
            return (
                render_template(
                    "income/edit.html",
                    form=form,
                    record=record,
                    record_type=record_type,
                    record_type_label=RECORD_TYPE_LABELS[record_type],
                ),
                500,
            )

        flash(f"{RECORD_TYPE_LABELS[record_type]} record updated successfully.", "success")
        return redirect(
            url_for("income.record_detail", record_type=record_type, record_id=record.id)
        )

    status_code = 400 if request.method == "POST" else 200
    return (
        render_template(
            "income/edit.html",
            form=form,
            record=record,
            record_type=record_type,
            record_type_label=RECORD_TYPE_LABELS[record_type],
        ),
        status_code,
    )


@income_bp.route(
    "/records/<string:record_type>/<int:record_id>/delete", methods=["POST"]
)
@active_user_required
def delete_record(record_type: str, record_id: int):
    """Delete a user-owned income record safely (POST + CSRF protected)."""
    record = get_record_for_user(record_type, record_id, current_user.id)
    fy = record.financial_year
    try:
        delete_income_record(record, current_user.id)
    except IncomeServiceError as exc:
        flash(str(exc), "error")
        return redirect(
            url_for("income.record_detail", record_type=record_type, record_id=record_id)
        )

    flash(f"{RECORD_TYPE_LABELS[record_type]} record deleted.", "info")
    return redirect(url_for("income.overview", fy=fy))
