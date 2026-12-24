"""Database models for the Indian Tax Library, bookmarks, and view history."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Final

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


LIBRARY_CATEGORY_CHOICES: Final[list[tuple[str, str]]] = [
    ("official_websites", "Official Government Websites"),
    ("acts_rules", "Income Tax Acts & Rules"),
    ("sections_concepts", "Tax Sections & Concepts"),
    ("circulars_notifications", "Circulars & Notifications"),
    ("books_materials", "Books & Study Materials"),
    ("tutorials_learning", "Tutorials & Learning Resources"),
]

VERIFICATION_STATUS_CHOICES: Final[list[tuple[str, str]]] = [
    ("verified_official", "Verified Official"),
    ("pending_verification", "Pending Verification"),
    ("outdated", "Outdated"),
    ("archived", "Archived"),
]

LIBRARY_CATEGORY_LABELS: Final[dict[str, str]] = dict(LIBRARY_CATEGORY_CHOICES)
VERIFICATION_STATUS_LABELS: Final[dict[str, str]] = dict(VERIFICATION_STATUS_CHOICES)

VALID_LIBRARY_CATEGORIES: Final[tuple[str, ...]] = tuple(k for k, _ in LIBRARY_CATEGORY_CHOICES)
VALID_VERIFICATION_STATUSES: Final[tuple[str, ...]] = tuple(k for k, _ in VERIFICATION_STATUS_CHOICES)


class TaxResource(db.Model):
    """Structured Indian income-tax reference resource linked into RAG retrieval."""

    __tablename__ = "tax_resources"
    __table_args__ = (
        CheckConstraint(
            "category IN ('official_websites','acts_rules','sections_concepts',"
            "'circulars_notifications','books_materials','tutorials_learning')",
            name="ck_tax_res_category",
        ),
        CheckConstraint(
            "verification_status IN ('verified_official','pending_verification','outdated','archived')",
            name="ck_tax_res_verif_status",
        ),
        Index("ix_tax_res_cat_fy_status", "category", "applicable_fy", "verification_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    organisation: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    content_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    tax_section: Mapped[str | None] = mapped_column(String(120), nullable=True)
    applicable_fy: Mapped[str] = mapped_column(String(32), nullable=False, default="2025-26", index=True)
    legal_framework: Mapped[str] = mapped_column(
        String(80), nullable=False, default="Income-tax Act, 1961"
    )
    resource_type: Mapped[str] = mapped_column(String(60), nullable=False, default="Official Portal")
    source_url: Mapped[str] = mapped_column(String(500), nullable=False)
    document_format: Mapped[str | None] = mapped_column(String(40), nullable=True)
    reference_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    author_or_publisher: Mapped[str | None] = mapped_column(String(180), nullable=True)
    edition_year: Mapped[str | None] = mapped_column(String(40), nullable=True)
    availability: Mapped[str | None] = mapped_column(String(120), nullable=True)
    publication_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    # New admin-added items default strictly to pending_verification (never auto-verified).
    verification_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pending_verification", index=True
    )
    is_official: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    content_version: Mapped[str] = mapped_column(String(24), nullable=False, default="1.0")
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    @property
    def category_label(self) -> str:
        return LIBRARY_CATEGORY_LABELS.get(self.category, self.category)

    @property
    def status_label(self) -> str:
        return VERIFICATION_STATUS_LABELS.get(self.verification_status, self.verification_status)


class ResourceBookmark(db.Model):
    """Per-user bookmark of a Library resource."""

    __tablename__ = "resource_bookmarks"
    __table_args__ = (
        UniqueConstraint("user_id", "resource_id", name="uq_bookmark_user_resource"),
        Index("ix_bookmark_user_created", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    resource_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tax_resources.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)


class ResourceViewHistory(db.Model):
    """Tracks recently viewed Library resources per user."""

    __tablename__ = "resource_view_history"
    __table_args__ = (
        UniqueConstraint("user_id", "resource_id", name="uq_res_view_user_resource"),
        Index("ix_res_view_user_time", "user_id", "viewed_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    resource_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tax_resources.id", ondelete="CASCADE"), nullable=False, index=True
    )
    viewed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )
