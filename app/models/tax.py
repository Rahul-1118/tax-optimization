"""Database model for persisted tax calculation snapshots (Phase 4).

Historical results are stored purely as point-in-time snapshots bound to the
authenticated user and accompanied by a ``source_fingerprint`` SHA-256 hash so
the UI can clearly indicate whenever underlying income or profile records have
changed since the calculation was saved.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db


def _utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class TaxCalculation(db.Model):
    """Saved Old vs New Regime tax calculation snapshot."""

    __tablename__ = "tax_calculations"
    __table_args__ = (
        Index("ix_tax_calc_user_fy_created", "user_id", "financial_year", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    financial_year: Mapped[str] = mapped_column(String(7), nullable=False, index=True)
    assessment_year: Mapped[str] = mapped_column(String(7), nullable=False)
    rules_version: Mapped[str] = mapped_column(String(40), nullable=False)
    selected_regime: Mapped[str] = mapped_column(String(16), nullable=False, default="both")

    old_taxable_income: Mapped[Decimal] = mapped_column(
        Numeric(14, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )
    new_taxable_income: Mapped[Decimal] = mapped_column(
        Numeric(14, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )
    old_tax_liability: Mapped[Decimal] = mapped_column(
        Numeric(14, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )
    new_tax_liability: Mapped[Decimal] = mapped_column(
        Numeric(14, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )
    lower_tax_regime: Mapped[str] = mapped_column(String(16), nullable=False)
    tax_difference: Mapped[Decimal] = mapped_column(
        Numeric(14, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )

    # SHA-256 fingerprint of profile + income records at calculation time
    source_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    # JSON snapshot containing full Old & New breakdowns, warnings & unsupported flags
    breakdown_json: Mapped[str] = mapped_column(Text, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )

    def load_breakdown(self) -> dict[str, Any]:
        """Deserialise the saved calculation breakdown safely."""
        try:
            return json.loads(self.breakdown_json)
        except (TypeError, ValueError):
            return {}
