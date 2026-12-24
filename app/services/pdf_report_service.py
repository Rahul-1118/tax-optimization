"""Professional PDF tax report generator using ReportLab (Phase 7).

Security notes:
- Files are written strictly inside ``instance/reports/`` (never ``static/``).
- Unpredictable UUID filenames are generated; directory traversal is blocked.
- Every monetary figure comes directly from Phase 4/5 verified engines.
- Never claims to be an official Income Tax Department document.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from flask import current_app

from app.extensions import db
from app.models.report import GeneratedReport
from app.models.user import User
from app.services.tax_optimisation_service import build_optimisation_report
from app.utils.financial_year import format_ay_label, format_fy_label, to_decimal

REPORT_DISCLAIMER = (
    "This report is generated using the financial information provided by the user and "
    "the tax rules configured for the selected financial year. It is intended for "
    "informational purposes and should be verified before filing an income tax return."
)

# ArthaLedger Editorial Swiss-FinTech brand palette
_PRIMARY_HEX = "#141619"
_ACCENT_BG_HEX = "#EDF2FF"
_MUTED_TEXT_HEX = "#4F5560"
_BORDER_HEX = "#E0D9CC"
_ALT_ROW_HEX = "#F7F4EE"


def _pdf_safe(text: str) -> str:
    """Replace symbols absent from built-in PDF Helvetica (e.g. ₹, en-dash)."""
    return (
        str(text or "")
        .replace("\u20b9", "Rs. ")
        .replace("\u2013", "-")
        .replace("\u2014", "-")
    )


def _pdf_inr(value: Decimal | int | float | str | None) -> str:
    """Format INR cleanly with ASCII 'Rs.' for universal built-in PDF Helvetica support."""
    amount = to_decimal(value)
    sign = "-" if amount < 0 else ""
    abs_amount = abs(amount)
    formatted = f"{abs_amount:.2f}"
    integer_part, decimal_part = formatted.split(".")

    if len(integer_part) > 3:
        last_three = integer_part[-3:]
        remaining = integer_part[:-3]
        groups: list[str] = []
        while len(remaining) > 2:
            groups.insert(0, remaining[-2:])
            remaining = remaining[:-2]
        if remaining:
            groups.insert(0, remaining)
        grouped = f"{','.join(groups)},{last_three}"
    else:
        grouped = integer_part

    return f"{sign}Rs. {grouped}.{decimal_part}"


def get_reports_directory() -> Path:
    """Return the secure non-public server storage directory for PDF reports."""
    configured = current_app.config.get("REPORTS_DIR")
    reports_dir = (
        Path(configured).resolve()
        if configured
        else (Path(current_app.instance_path).resolve() / "reports")
    )
    reports_dir.mkdir(parents=True, exist_ok=True)
    return reports_dir


def resolve_safe_report_path(storage_key: str) -> Path | None:
    """Resolve ``storage_key`` safely inside ``instance/reports/`` preventing traversal."""
    if not storage_key or "/" in storage_key or "\\" in storage_key or ".." in storage_key:
        return None
    if not storage_key.endswith(".pdf"):
        return None
    base_dir = get_reports_directory().resolve()
    candidate = (base_dir / storage_key).resolve()
    try:
        candidate.relative_to(base_dir)
    except ValueError:
        return None
    return candidate


def _styled_table(data: list[list[Any]], col_widths: list[float]) -> Any:
    from reportlab.lib import colors
    from reportlab.platypus import Table, TableStyle

    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(_PRIMARY_HEX)),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 8.5),
                ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 1), (-1, -1), 8.5),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor(_ALT_ROW_HEX)]),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor(_BORDER_HEX)),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return tbl


def generate_tax_pdf_report(
    user: User,
    financial_year: str,
    title: str | None = None,
) -> GeneratedReport:
    """Generate a multi-page ReportLab PDF using verified Phase 4/5 outputs."""
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import (
            PageBreak,
            Paragraph,
            SimpleDocTemplate,
            Spacer,
        )
    except ImportError as exc:
        raise RuntimeError(
            "PDF report generation is unavailable in this runtime because ReportLab is not installed."
        ) from exc

    primary = colors.HexColor(_PRIMARY_HEX)
    muted_text = colors.HexColor(_MUTED_TEXT_HEX)
    border = colors.HexColor(_BORDER_HEX)

    opt_report = build_optimisation_report(user, financial_year)
    comp = opt_report.baseline
    ded = opt_report.deduction_summary
    old_r = comp.old_result
    new_r = comp.new_result

    fy_lbl = _pdf_safe(format_fy_label(financial_year))
    ay_lbl = _pdf_safe(format_ay_label(financial_year))
    report_title = _pdf_safe((title or f"Indian Tax Planning Report - {fy_lbl}").strip()[:160])
    storage_key = f"{uuid.uuid4().hex}.pdf"
    target_path = resolve_safe_report_path(storage_key)
    if target_path is None:
        raise RuntimeError("Could not allocate secure report storage path.")

    generated_at = datetime.now(timezone.utc)
    styles = getSampleStyleSheet()

    h1 = ParagraphStyle(
        "ReportH1", parent=styles["Heading1"], fontSize=18, textColor=primary, spaceAfter=6
    )
    h2 = ParagraphStyle(
        "ReportH2", parent=styles["Heading2"], fontSize=12.5, textColor=primary, spaceBefore=12, spaceAfter=6
    )
    body = ParagraphStyle("ReportBody", parent=styles["Normal"], fontSize=9, leading=13, textColor=colors.HexColor("#1C1D1F"))
    muted = ParagraphStyle("ReportMuted", parent=styles["Normal"], fontSize=8, leading=11, textColor=muted_text)
    small = ParagraphStyle("ReportSmall", parent=styles["Normal"], fontSize=8, leading=10.5)

    def _header_footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica-Bold", 8)
        canvas.setFillColor(primary)
        canvas.drawString(18 * mm, A4[1] - 12 * mm, "AI-Powered Indian Tax Planning and Optimisation System")
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(muted_text)
        canvas.drawRightString(A4[0] - 18 * mm, A4[1] - 12 * mm, f"{fy_lbl} ({ay_lbl})")
        canvas.setStrokeColor(border)
        canvas.line(18 * mm, A4[1] - 14 * mm, A4[0] - 18 * mm, A4[1] - 14 * mm)
        canvas.line(18 * mm, 14 * mm, A4[0] - 18 * mm, 14 * mm)
        canvas.drawString(18 * mm, 10 * mm, f"Estimated Report | Rules: {comp.rules_version}")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        str(target_path),
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
        title=report_title,
        author="AI-Powered Indian Tax Planning and Optimisation System",
    )

    page_w = A4[0] - 36 * mm
    story: list[Any] = []

    # ------------------------------------------------------------------
    # Page 1: Tax Summary
    # ------------------------------------------------------------------
    story.append(Paragraph(report_title, h1))
    story.append(
        Paragraph(
            f"Prepared for: <b>{user.full_name}</b> &nbsp;|&nbsp; "
            f"Financial Year: <b>{fy_lbl}</b> &nbsp;|&nbsp; "
            f"Assessment Year: <b>{ay_lbl}</b><br/>"
            f"Generated on: {generated_at.strftime('%d %b %Y, %H:%M UTC')} &nbsp;|&nbsp; "
            f"Status: Estimated (not an official Income Tax Department filing)",
            muted,
        )
    )
    story.append(Spacer(1, 6 * mm))

    story.append(Paragraph("Executive Tax Summary", h2))
    summary_rows = [
        ["Metric", "Old Tax Regime", "New Tax Regime (u/s 115BAC)"],
        ["Gross Salary", _pdf_inr(old_r.heads.gross_salary), _pdf_inr(new_r.heads.gross_salary)],
        ["Standard Deduction", _pdf_inr(old_r.heads.standard_deduction_salary), _pdf_inr(new_r.heads.standard_deduction_salary)],
        ["Total Eligible Deductions", _pdf_inr(ded.total_eligible_old), _pdf_inr(ded.total_eligible_new)],
        ["Total Taxable Income (u/s 288A)", _pdf_inr(old_r.total_taxable_income), _pdf_inr(new_r.total_taxable_income)],
        ["Tax Before Rebate", _pdf_inr(old_r.tax_before_rebate), _pdf_inr(new_r.tax_before_rebate)],
        ["Section 87A Rebate / Relief", _pdf_inr(old_r.rebate.total_relief), _pdf_inr(new_r.rebate.total_relief)],
        ["Surcharge (Net)", _pdf_inr(old_r.surcharge.net_surcharge), _pdf_inr(new_r.surcharge.net_surcharge)],
        ["Health & Education Cess (4%)", _pdf_inr(old_r.cess), _pdf_inr(new_r.cess)],
        ["Final Estimated Liability (u/s 288B)", _pdf_inr(old_r.final_tax_liability), _pdf_inr(new_r.final_tax_liability)],
    ]
    story.append(_styled_table(summary_rows, [page_w * 0.46, page_w * 0.27, page_w * 0.27]))
    story.append(Spacer(1, 5 * mm))

    lower_label = (
        "Equal in both regimes"
        if comp.lower_tax_regime == "equal"
        else f"{comp.lower_tax_regime.upper()} Tax Regime (Estimated difference: {_pdf_inr(comp.tax_difference)})"
    )
    story.append(
        Paragraph(
            f"<b>Comparison Outcome:</b> {lower_label}<br/>{comp.explanation}",
            body,
        )
    )
    story.append(Spacer(1, 5 * mm))
    story.append(Paragraph(f"<b>Disclaimer:</b> {REPORT_DISCLAIMER}", muted))

    # ------------------------------------------------------------------
    # Page 2: Income Breakdown
    # ------------------------------------------------------------------
    story.append(PageBreak())
    story.append(Paragraph("Income Breakdown", h1))
    income_rows = [
        ["Income Head", "Old Regime Computation", "New Regime Computation"],
        ["Gross Salary (excl. emp. contrib.)", _pdf_inr(old_r.heads.gross_salary), _pdf_inr(new_r.heads.gross_salary)],
        ["Employer Contributions (noted)", _pdf_inr(old_r.heads.employer_contributions_noted), _pdf_inr(new_r.heads.employer_contributions_noted)],
        ["Net Salary (after std. ded. & HRA)", _pdf_inr(old_r.heads.net_salary), _pdf_inr(new_r.heads.net_salary)],
        ["House Property Income / Loss", _pdf_inr(old_r.heads.house_property_taxable), _pdf_inr(new_r.heads.house_property_taxable)],
        ["Other Sources (excl. dividend)", _pdf_inr(old_r.heads.other_sources_slab), _pdf_inr(new_r.heads.other_sources_slab)],
        ["Dividend Income", _pdf_inr(old_r.heads.dividend_income), _pdf_inr(new_r.heads.dividend_income)],
        ["Business / Professional (entered)", _pdf_inr(old_r.heads.business_professional_amount), _pdf_inr(new_r.heads.business_professional_amount)],
        ["Agricultural Income (exempt u/s 10(1))", _pdf_inr(old_r.heads.agricultural_income), _pdf_inr(new_r.heads.agricultural_income)],
        ["STCG u/s 111A (20%)", _pdf_inr(old_r.heads.stcg_111a), _pdf_inr(new_r.heads.stcg_111a)],
        ["LTCG u/s 112A (taxable > Rs. 1.25L)", _pdf_inr(old_r.heads.ltcg_112a_taxable), _pdf_inr(new_r.heads.ltcg_112a_taxable)],
        ["LTCG u/s 112 (12.5%)", _pdf_inr(old_r.heads.ltcg_112_taxable), _pdf_inr(new_r.heads.ltcg_112_taxable)],
    ]
    story.append(_styled_table(income_rows, [page_w * 0.46, page_w * 0.27, page_w * 0.27]))

    # ------------------------------------------------------------------
    # Page 3: Deduction Analysis
    # ------------------------------------------------------------------
    story.append(PageBreak())
    story.append(Paragraph("Deduction & Exemption Analysis", h1))
    ded_rows = [["Section", "Claimed", "Eligible (Old)", "Eligible (New)", "Notes"]]
    for s in ded.section_summaries:
        ded_rows.append(
            [
                Paragraph(_pdf_safe(s.label), small),
                _pdf_inr(s.claimed),
                _pdf_inr(s.eligible_old),
                _pdf_inr(s.eligible_new),
                Paragraph(_pdf_safe(s.note), small),
            ]
        )
    story.append(
        _styled_table(
            ded_rows,
            [page_w * 0.26, page_w * 0.15, page_w * 0.15, page_w * 0.15, page_w * 0.29],
        )
    )

    # ------------------------------------------------------------------
    # Page 4: Tax Calculation Details (Slabs)
    # ------------------------------------------------------------------
    story.append(PageBreak())
    story.append(Paragraph("Slab-Wise Tax Calculation Details", h1))

    for title_lbl, res in [("New Tax Regime (Section 115BAC)", new_r), ("Old Tax Regime", old_r)]:
        story.append(Paragraph(title_lbl, h2))
        slab_rows = [["Slab Bracket", "Rate", "Taxable in Slab", "Tax Amount"]]
        for sl in res.slab_breakdown:
            slab_rows.append(
                [
                    _pdf_safe(sl.label),
                    f"{int(sl.rate * 100)}%",
                    _pdf_inr(sl.taxable_amount),
                    _pdf_inr(sl.tax_amount),
                ]
            )
        story.append(_styled_table(slab_rows, [page_w * 0.40, page_w * 0.12, page_w * 0.24, page_w * 0.24]))
        story.append(
            Paragraph(
                f"Special-Rate Tax: {_pdf_inr(res.special_rate_tax_total)} &nbsp;|&nbsp; "
                f"Rebate / Relief: {_pdf_inr(res.rebate.total_relief)} &nbsp;|&nbsp; "
                f"Surcharge: {_pdf_inr(res.surcharge.net_surcharge)} &nbsp;|&nbsp; "
                f"Cess (4%): {_pdf_inr(res.cess)} &nbsp;|&nbsp; "
                f"<b>Final: {_pdf_inr(res.final_tax_liability)}</b>",
                small,
            )
        )
        story.append(Spacer(1, 3 * mm))

    # ------------------------------------------------------------------
    # Page 5: Optimisation, Limitations & Guidance
    # ------------------------------------------------------------------
    story.append(PageBreak())
    story.append(Paragraph("Tax Optimisation & Important Limitations", h1))

    if opt_report.insights:
        ins_rows = [["Section", "Remaining Limit", "Est. Old Tax Impact", "Guidance"]]
        for ins in opt_report.insights:
            ins_rows.append(
                [
                    _pdf_safe(ins.section),
                    _pdf_inr(ins.remaining_limit),
                    _pdf_inr(ins.potential_old_tax_saving),
                    Paragraph(_pdf_safe(ins.message), small),
                ]
            )
        story.append(_styled_table(ins_rows, [page_w * 0.16, page_w * 0.19, page_w * 0.19, page_w * 0.46]))
    else:
        story.append(Paragraph("No unused deduction headroom insights are available for the currently entered data.", body))

    if comp.warnings or comp.unsupported_flags:
        story.append(Paragraph("Warnings & Unsupported Scenarios", h2))
        for msg in list(comp.unsupported_flags) + list(comp.warnings):
            story.append(Paragraph(f"- {_pdf_safe(msg)}", body))

    story.append(Spacer(1, 6 * mm))
    story.append(Paragraph(f"<b>Educational Disclaimer:</b> {REPORT_DISCLAIMER}", muted))

    doc.build(story, onFirstPage=_header_footer, onLaterPages=_header_footer)

    file_size = target_path.stat().st_size if target_path.exists() else 0
    report = GeneratedReport(
        user_id=user.id,
        title=report_title,
        financial_year=financial_year,
        assessment_year=comp.assessment_year,
        report_type="comprehensive_tax_report",
        rules_version=comp.rules_version,
        storage_key=storage_key,
        file_size_bytes=file_size,
        status="ready",
    )
    db.session.add(report)
    db.session.commit()
    return report
