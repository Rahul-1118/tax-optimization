"""Database model for securely stored PDF tax report metadata (Phase 7).

Actual PDF files live outside ``static/`` inside ``instance/reports/`` under
unpredictable UUID filenames. Only the authenticated owner may download or
delete a report.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db
from app.utils.financial_year import DEFAULT_FINANCIAL_YEAR, get_assessment_year


def _utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class GeneratedReport(db.Model):
    """Metadata record for a user-generated downloadable PDF tax report."""

    __tablename__ = "generated_reports"
    __table_args__ = (
        Index("ix_reports_user_created", "user_id", "created_at"),
        Index("ix_reports_user_fy", "user_id", "financial_year"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    financial_year: Mapped[str] = mapped_column(
        String(7), nullable=False, default=DEFAULT_FINANCIAL_YEAR
    )
    assessment_year: Mapped[str] = mapped_column(
        String(7), nullable=False, default=lambda: get_assessment_year(DEFAULT_FINANCIAL_YEAR)
    )
    report_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="comprehensive_tax_report"
    )
    rules_version: Mapped[str] = mapped_column(String(40), nullable=False)
    # Random UUID storage filename ONLY (never a path; resolved safely on disk)
    storage_key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ready")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
