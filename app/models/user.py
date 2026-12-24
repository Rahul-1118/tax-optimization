"""User database model for authentication and taxpayer profile management.

Collects only the fields required for Indian income-tax planning profile context.
Does NOT store PAN, Aadhaar, bank account numbers, or other sensitive IDs.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Final

from flask_login import UserMixin
from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db

RESIDENTIAL_STATUS_CHOICES: Final[list[tuple[str, str]]] = [
    ("resident", "Resident and Ordinarily Resident (ROR)"),
    ("rnor", "Resident but Not Ordinarily Resident (RNOR)"),
    ("non_resident", "Non-Resident (NR)"),
]

EMPLOYMENT_TYPE_CHOICES: Final[list[tuple[str, str]]] = [
    ("salaried", "Salaried"),
    ("self_employed", "Self-employed"),
    ("business", "Business"),
    ("professional", "Professional"),
    ("other", "Other"),
]

VALID_RESIDENTIAL_STATUSES: Final[tuple[str, ...]] = tuple(
    value for value, _ in RESIDENTIAL_STATUS_CHOICES
)
VALID_EMPLOYMENT_TYPES: Final[tuple[str, ...]] = tuple(
    value for value, _ in EMPLOYMENT_TYPE_CHOICES
)


def _utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def normalize_email(email: str) -> str:
    """Normalise an email address for consistent uniqueness checks and storage."""
    return email.strip().lower()


class User(db.Model, UserMixin):
    """Registered taxpayer account with profile metadata and session versioning."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "residential_status IN ('resident', 'rnor', 'non_resident')",
            name="ck_users_residential_status",
        ),
        CheckConstraint(
            "employment_type IN ('salaried', 'self_employed', 'business', 'professional', 'other')",
            name="ck_users_employment_type",
        ),
        CheckConstraint(
            "session_version >= 1",
            name="ck_users_session_version_positive",
        ),
        Index("ix_users_active_status", "is_active", "residential_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(
        String(254), unique=True, nullable=False, index=True
    )
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    phone_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    residential_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="resident", index=True
    )
    employment_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="salaried"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, index=True
    )
    # Administrator flag restricting Indian Tax Library content management.
    is_admin: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    # Incremented on password change / forced logout to invalidate all prior sessions.
    session_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        onupdate=_utc_now,
    )

    def set_email(self, email: str) -> None:
        """Assign a normalised email address."""
        cleaned = normalize_email(email)
        if not cleaned:
            raise ValueError("Email address cannot be empty.")
        self.email = cleaned

    def set_password(self, raw_password: str) -> None:
        """Hash and store a password using Werkzeug's secure default algorithm."""
        if not raw_password:
            raise ValueError("Password cannot be empty.")
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password: str) -> bool:
        """Verify a candidate plain-text password against the stored hash."""
        if not raw_password or not self.password_hash:
            return False
        return check_password_hash(self.password_hash, raw_password)

    def increment_session_version(self) -> None:
        """Invalidate all existing session and remember-me cookies for this user."""
        self.session_version = (self.session_version or 1) + 1

    def get_id(self) -> str:
        """Return a versioned session identifier bound to ``session_version``."""
        return f"{self.id}:{self.session_version}"

    @property
    def initials(self) -> str:
        """Return up to two uppercase initials derived from ``full_name``."""
        parts = [p for p in self.full_name.strip().split() if p]
        if not parts:
            return "U"
        if len(parts) == 1:
            return parts[0][:2].upper()
        return f"{parts[0][0]}{parts[-1][0]}".upper()

    @property
    def residential_status_label(self) -> str:
        """Return human-readable Indian tax residential status label."""
        return dict(RESIDENTIAL_STATUS_CHOICES).get(
            self.residential_status, self.residential_status
        )

    @property
    def employment_type_label(self) -> str:
        """Return human-readable employment type label."""
        return dict(EMPLOYMENT_TYPE_CHOICES).get(
            self.employment_type, self.employment_type
        )

    def __repr__(self) -> str:
        return f"<User email={self.email!r} active={self.is_active}>"
