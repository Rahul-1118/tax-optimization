"""Controlled, read-only tool registry for the AI Tax Assistant.

Every tool strictly wraps existing deterministic backend services (Phases 3–7),
enforces authenticated user ownership, validates arguments server-side, and
NEVER executes LLM-generated SQL, Python, or shell commands.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from app.models.report import GeneratedReport
from app.models.user import User
from app.services.ai.knowledge_service import retrieve_relevant_knowledge
from app.services.deduction_service import get_user_deduction_summary
from app.services.income_service import build_income_overview
from app.services.tax_optimisation_service import build_optimisation_report
from app.utils.financial_year import DEFAULT_FINANCIAL_YEAR, is_valid_fy


@dataclass(frozen=True)
class ToolSpec:
    """Metadata describing a registered read-only assistant tool."""

    name: str
    description: str
    requires_personal_data: bool
    handler: Callable[[User, str, str], dict[str, Any]]


def _safe_fy(financial_year: str) -> str:
    fy = (financial_year or DEFAULT_FINANCIAL_YEAR).strip()
    return fy if is_valid_fy(fy) else DEFAULT_FINANCIAL_YEAR


def _tool_calculate_tax(user: User, fy: str, _q: str) -> dict[str, Any]:
    comp = build_optimisation_report(user, _safe_fy(fy)).baseline
    return {
        "financial_year": comp.financial_year,
        "rules_version": comp.rules_version,
        "has_income_records": comp.has_income_records,
        "old_taxable_income": str(comp.old_result.total_taxable_income),
        "old_final_tax": str(comp.old_result.final_tax_liability),
        "new_taxable_income": str(comp.new_result.total_taxable_income),
        "new_final_tax": str(comp.new_result.final_tax_liability),
        "lower_tax_regime": comp.lower_tax_regime,
        "tax_difference": str(comp.tax_difference),
    }


def _tool_compare_tax_regimes(user: User, fy: str, q: str) -> dict[str, Any]:
    return _tool_calculate_tax(user, fy, q)


def _tool_get_income_summary(user: User, fy: str, _q: str) -> dict[str, Any]:
    overview = build_income_overview(user.id, _safe_fy(fy))
    return {
        "financial_year": _safe_fy(fy),
        "salary_total": str(overview["salary_total"]),
        "employer_contributions_total": str(overview["employer_contributions_total"]),
        "other_total": str(overview["other_total"]),
        "hp_gross_rent_total": str(overview["hp_gross_rent_total"]),
        "cg_count": overview["cg_count"],
        "total_recorded_income": str(overview["total_recorded_income"]),
    }


def _tool_get_deduction_summary(user: User, fy: str, _q: str) -> dict[str, Any]:
    _, summary = get_user_deduction_summary(user, _safe_fy(fy))
    return {
        "financial_year": _safe_fy(fy),
        "total_claimed": str(summary.total_claimed),
        "total_eligible_old": str(summary.total_eligible_old),
        "total_eligible_new": str(summary.total_eligible_new),
        "sec_80cce_eligible": str(summary.sec_80cce_eligible),
        "sec_80cce_remaining": str(summary.sec_80cce_remaining),
    }


def _tool_get_tax_saving_opportunities(user: User, fy: str, _q: str) -> dict[str, Any]:
    report = build_optimisation_report(user, _safe_fy(fy))
    return {
        "financial_year": _safe_fy(fy),
        "insights": [
            {
                "section": i.section,
                "title": i.title,
                "remaining_limit": str(i.remaining_limit),
                "potential_old_tax_saving": str(i.potential_old_tax_saving),
            }
            for i in report.insights
        ],
    }


def _tool_get_tax_calculation_breakdown(user: User, fy: str, _q: str) -> dict[str, Any]:
    comp = build_optimisation_report(user, _safe_fy(fy)).baseline
    return {
        "financial_year": comp.financial_year,
        "rules_version": comp.rules_version,
        "old": {
            "gross_salary": str(comp.old_result.heads.gross_salary),
            "std_deduction": str(comp.old_result.heads.standard_deduction_salary),
            "slab_tax": str(comp.old_result.normal_slab_tax),
            "special_rate_tax": str(comp.old_result.special_rate_tax_total),
            "rebate_87a": str(comp.old_result.rebate.total_relief),
            "surcharge": str(comp.old_result.surcharge.net_surcharge),
            "cess": str(comp.old_result.cess),
            "final_tax": str(comp.old_result.final_tax_liability),
        },
        "new": {
            "gross_salary": str(comp.new_result.heads.gross_salary),
            "std_deduction": str(comp.new_result.heads.standard_deduction_salary),
            "slab_tax": str(comp.new_result.normal_slab_tax),
            "special_rate_tax": str(comp.new_result.special_rate_tax_total),
            "rebate_87a": str(comp.new_result.rebate.total_relief),
            "surcharge": str(comp.new_result.surcharge.net_surcharge),
            "cess": str(comp.new_result.cess),
            "final_tax": str(comp.new_result.final_tax_liability),
        },
    }


def _tool_search_tax_law_reference(_user: User, fy: str, query: str) -> dict[str, Any]:
    entries = retrieve_relevant_knowledge(query, max_items=4, financial_year=_safe_fy(fy))
    return {
        "financial_year": _safe_fy(fy),
        "matches": [
            {
                "topic": e.topic,
                "section": e.tax_section,
                "source_name": e.source_name,
                "source_url": e.source_url,
            }
            for e in entries
        ],
    }


def _tool_get_tax_calendar(_user: User, _fy: str, _q: str) -> dict[str, Any]:
    # Lazy import prevents circular dependency between services and routes packages.
    from app.routes.workspace_routes import TAX_CALENDAR_FY2526

    return {
        "financial_year": "2025-26",
        "deadlines": [
            {"date": d["display_date"], "title": d["title"], "section": d["section"]}
            for d in TAX_CALENDAR_FY2526
        ],
    }


def _tool_get_tax_report_summary(user: User, fy: str, _q: str) -> dict[str, Any]:
    reports = (
        GeneratedReport.query.filter_by(user_id=user.id, financial_year=_safe_fy(fy))
        .order_by(GeneratedReport.created_at.desc())
        .limit(5)
        .all()
    )
    return {
        "financial_year": _safe_fy(fy),
        "report_count": len(reports),
        "recent_reports": [
            {"title": r.title, "created_at": r.created_at.strftime("%d %b %Y, %H:%M")}
            for r in reports
        ],
    }


TOOL_REGISTRY: dict[str, ToolSpec] = {
    "calculate_tax": ToolSpec(
        "calculate_tax", "Compute exact Old & New Regime tax using Phase 4 Decimal engine.", True, _tool_calculate_tax
    ),
    "compare_tax_regimes": ToolSpec(
        "compare_tax_regimes", "Compare Old vs New Tax Regime liabilities side-by-side.", True, _tool_compare_tax_regimes
    ),
    "get_income_summary": ToolSpec(
        "get_income_summary", "Fetch authenticated user's recorded income summary.", True, _tool_get_income_summary
    ),
    "get_deduction_summary": ToolSpec(
        "get_deduction_summary", "Fetch claimed vs eligible deductions and remaining limits.", True, _tool_get_deduction_summary
    ),
    "get_tax_saving_opportunities": ToolSpec(
        "get_tax_saving_opportunities", "Retrieve unused statutory deduction headroom insights.", True, _tool_get_tax_saving_opportunities
    ),
    "get_tax_calculation_breakdown": ToolSpec(
        "get_tax_calculation_breakdown", "Fetch step-by-step tax, rebate, surcharge, and cess breakdown.", True, _tool_get_tax_calculation_breakdown
    ),
    "search_tax_law_reference": ToolSpec(
        "search_tax_law_reference", "Search verified FY 2025–26 official rule snippets.", False, _tool_search_tax_law_reference
    ),
    "get_tax_calendar": ToolSpec(
        "get_tax_calendar", "List FY 2025–26 advance tax & ITR compliance deadlines.", False, _tool_get_tax_calendar
    ),
    "get_tax_report_summary": ToolSpec(
        "get_tax_report_summary", "Summarize user's generated PDF tax dossiers.", True, _tool_get_tax_report_summary
    ),
}


def list_public_tools() -> list[dict[str, Any]]:
    """Return safe catalog metadata for UI display (read-only tools only)."""
    return [
        {
            "name": spec.name,
            "description": spec.description,
            "requires_personal_data": spec.requires_personal_data,
            "mode": "read_only",
        }
        for spec in TOOL_REGISTRY.values()
    ]


def select_tools_for_question(question: str, *, include_personal_data: bool) -> list[str]:
    """Deterministically select authorised read-only tools relevant to ``question``."""
    lowered = (question or "").lower()
    selected: list[str] = ["search_tax_law_reference"]

    if any(k in lowered for k in ("deadline", "calendar", "due date", "advance tax")):
        selected.append("get_tax_calendar")
    if include_personal_data:
        if any(k in lowered for k in ("report", "pdf", "dossier")):
            selected.append("get_tax_report_summary")
        if any(k in lowered for k in ("my income", "salary", "how much did i earn")):
            selected.append("get_income_summary")
        if any(k in lowered for k in ("my deduction", "show my deduction", "can i claim", "80d", "80c")):
            selected.append("get_deduction_summary")
        if any(k in lowered for k in ("save tax", "reduce", "optimis", "action plan", "opportunity")):
            selected.append("get_tax_saving_opportunities")
        if any(k in lowered for k in ("step by step", "breakdown", "explain my tax")):
            selected.append("get_tax_calculation_breakdown")
        elif any(k in lowered for k in ("compare", "better for me", "which regime")):
            selected.append("compare_tax_regimes")
        elif any(k in lowered for k in ("calculate", "how much tax", "my tax", "i pay", "i owe")):
            selected.append("calculate_tax")

    return list(dict.fromkeys(selected))


def execute_tool(name: str, user: User, financial_year: str, query: str) -> dict[str, Any]:
    """Execute one allowlisted read-only tool for the authenticated user."""
    spec = TOOL_REGISTRY.get(name)
    if spec is None:
        raise ValueError(f"Unknown or disallowed assistant tool: '{name}'.")
    return spec.handler(user, _safe_fy(financial_year), query)
