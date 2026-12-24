"""Authenticated Tax Analytics, Reports & secure PDF download routes (Phase 7)."""

from __future__ import annotations

import io

from flask import (
    Blueprint,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from flask_login import current_user

from app.extensions import db
from app.models.report import GeneratedReport
from app.services.analytics_service import build_analytics_payload
from app.services.authorization import active_user_required, ensure_owner, reject_tampered_user_id
from app.services.pdf_report_service import (
    REPORT_DISCLAIMER,
    generate_tax_pdf_report,
    resolve_safe_report_path,
)
from app.utils.financial_year import DEFAULT_FINANCIAL_YEAR, SUPPORTED_FINANCIAL_YEARS, is_valid_fy

reports_bp = Blueprint("reports", __name__, url_prefix="/reports")


def _resolve_fy() -> str:
    requested = (request.args.get("fy") or request.form.get("fy") or "").strip()
    return requested if is_valid_fy(requested) else DEFAULT_FINANCIAL_YEAR


def _get_report_for_user(report_id: int, user_id: int) -> GeneratedReport:
    report = db.session.get(GeneratedReport, report_id)
    if report is None:
        abort(404)
    ensure_owner(report.user_id, acting_user_id=user_id)
    return report


# ---------------------------------------------------------------------------
# UI Pages
# ---------------------------------------------------------------------------


@reports_bp.route("/", methods=["GET"])
@active_user_required
def analytics_dashboard():
    """Render the Tax Analytics Dashboard backed by real Phase 3-5 records."""
    reject_tampered_user_id(request.args.get("user_id"))
    fy = _resolve_fy()
    payload = build_analytics_payload(current_user, fy)
    return render_template(
        "reports/analytics.html",
        analytics=payload,
        selected_fy=fy,
        financial_years=SUPPORTED_FINANCIAL_YEARS,
        disclaimer=REPORT_DISCLAIMER,
    )


@reports_bp.route("/history", methods=["GET"])
@active_user_required
def history():
    """Display generated PDF report history for the authenticated user."""
    reject_tampered_user_id(request.args.get("user_id"))
    reports = (
        GeneratedReport.query.filter_by(user_id=current_user.id)
        .order_by(GeneratedReport.created_at.desc())
        .all()
    )
    return render_template(
        "reports/history.html",
        reports=reports,
        financial_years=SUPPORTED_FINANCIAL_YEARS,
        default_fy=DEFAULT_FINANCIAL_YEAR,
    )


# ---------------------------------------------------------------------------
# JSON Analytics APIs (consumed by Chart.js frontend)
# ---------------------------------------------------------------------------


@reports_bp.route("/api/analytics", methods=["GET"])
@active_user_required
def api_analytics():
    reject_tampered_user_id(request.args.get("user_id"))
    fy = _resolve_fy()
    return jsonify(build_analytics_payload(current_user, fy))


@reports_bp.route("/api/income", methods=["GET"])
@active_user_required
def api_income_analytics():
    reject_tampered_user_id(request.args.get("user_id"))
    payload = build_analytics_payload(current_user, _resolve_fy())
    return jsonify(payload["income_analytics"])


@reports_bp.route("/api/deductions", methods=["GET"])
@active_user_required
def api_deduction_analytics():
    reject_tampered_user_id(request.args.get("user_id"))
    payload = build_analytics_payload(current_user, _resolve_fy())
    return jsonify(payload["deduction_analytics"])


@reports_bp.route("/api/comparison", methods=["GET"])
@active_user_required
def api_comparison_analytics():
    reject_tampered_user_id(request.args.get("user_id"))
    payload = build_analytics_payload(current_user, _resolve_fy())
    return jsonify(payload["tax_comparison"])


@reports_bp.route("/api/insights", methods=["GET"])
@active_user_required
def api_insights():
    reject_tampered_user_id(request.args.get("user_id"))
    payload = build_analytics_payload(current_user, _resolve_fy())
    return jsonify({"insights": payload["insights"]})


@reports_bp.route("/api/history", methods=["GET"])
@active_user_required
def api_history():
    reports = (
        GeneratedReport.query.filter_by(user_id=current_user.id)
        .order_by(GeneratedReport.created_at.desc())
        .all()
    )
    return jsonify(
        {
            "reports": [
                {
                    "id": r.id,
                    "title": r.title,
                    "financial_year": r.financial_year,
                    "assessment_year": r.assessment_year,
                    "status": r.status,
                    "file_size_bytes": r.file_size_bytes,
                    "created_at": r.created_at.strftime("%d %b %Y, %H:%M"),
                }
                for r in reports
            ]
        }
    )


# ---------------------------------------------------------------------------
# PDF Report Generation, Secure Download & Safe Deletion
# ---------------------------------------------------------------------------


@reports_bp.route("/generate", methods=["POST"])
@active_user_required
def generate_report():
    """Generate and store a downloadable PDF report for the authenticated user."""
    reject_tampered_user_id(request.form.get("user_id"))
    fy = _resolve_fy()
    title = (request.form.get("title") or "").strip()[:160] or None

    try:
        generate_tax_pdf_report(current_user, fy, title=title)
    except RuntimeError as exc:
        flash(str(exc), "warning")
        return redirect(url_for("reports.history"))
    flash("PDF tax report generated and saved securely.", "success")
    return redirect(url_for("reports.history"))


@reports_bp.route("/<int:report_id>/download", methods=["GET"])
@active_user_required
def download_report(report_id: int):
    """Serve a generated PDF strictly to its authenticated owner."""
    report = _get_report_for_user(report_id, current_user.id)
    file_path = resolve_safe_report_path(report.storage_key)
    if file_path is None or not file_path.exists():
        abort(404)

    download_name = f"tax_report_fy_{report.financial_year}.pdf"
    pdf_bytes = file_path.read_bytes()
    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=download_name,
    )


@reports_bp.route("/<int:report_id>/delete", methods=["POST"])
@active_user_required
def delete_report(report_id: int):
    """Delete a user-owned report record and safely remove its PDF file from disk."""
    report = _get_report_for_user(report_id, current_user.id)
    file_path = resolve_safe_report_path(report.storage_key)
    if file_path is not None and file_path.exists():
        try:
            file_path.unlink()
        except OSError:
            pass

    db.session.delete(report)
    db.session.commit()
    flash("Report deleted safely. Your income and deduction records remain intact.", "info")
    return redirect(url_for("reports.history"))
