"""Authentication and user-management business logic service."""

from __future__ import annotations

import logging
from datetime import date

from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.extensions import db
from app.models.user import User, normalize_email

logger = logging.getLogger(__name__)


class AuthServiceError(Exception):
    """Domain-level error safe to present to end users."""


class DuplicateEmailError(AuthServiceError):
    """Raised when registering with an email that already exists."""


class InvalidCredentialsError(AuthServiceError):
    """Raised when email/password verification fails."""


class InactiveAccountError(AuthServiceError):
    """Raised when a valid account has been deactivated."""


def register_user(
    *,
    full_name: str,
    email: str,
    password: str,
) -> User:
    """Create and persist a new active taxpayer account.

    Raises:
        DuplicateEmailError: If the normalised email is already registered.
        AuthServiceError: If persistence fails unexpectedly.
    """
    cleaned_email = normalize_email(email)
    existing = User.query.filter_by(email=cleaned_email).first()
    if existing is not None:
        raise DuplicateEmailError("An account with this email address already exists.")

    user = User(
        full_name=full_name.strip(),
        email=cleaned_email,
        is_active=True,
        session_version=1,
    )
    user.set_password(password)

    try:
        db.session.add(user)
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        logger.warning("Duplicate registration race caught for email hash/domain.")
        raise DuplicateEmailError(
            "An account with this email address already exists."
        ) from exc
    except SQLAlchemyError as exc:
        db.session.rollback()
        logger.exception("Database error while registering user: %s", exc)
        raise AuthServiceError(
            "We could not create your account right now. Please try again."
        ) from exc

    return user


def authenticate_user(email: str, password: str) -> User:
    """Authenticate an account safely without leaking account existence.

    Raises:
        InvalidCredentialsError: If email is unknown or password does not match.
        InactiveAccountError: If credentials match an inactive account.
    """
    cleaned_email = normalize_email(email)
    user = User.query.filter_by(email=cleaned_email).first()

    if user is None or not user.check_password(password):
        raise InvalidCredentialsError("Invalid email address or password.")

    if not user.is_active:
        raise InactiveAccountError(
            "This account is currently inactive. Please contact support."
        )

    return user


def update_user_profile(
    user: User,
    *,
    full_name: str,
    date_of_birth: date | None,
    phone_number: str | None,
    residential_status: str,
    employment_type: str,
) -> User:
    """Persist validated profile updates for ``user`` (never modifies email or role)."""
    user.full_name = full_name.strip()
    user.date_of_birth = date_of_birth
    user.phone_number = phone_number.strip() if phone_number else None
    user.residential_status = residential_status
    user.employment_type = employment_type

    try:
        db.session.commit()
    except SQLAlchemyError as exc:
        db.session.rollback()
        logger.exception("Database error while updating user profile: %s", exc)
        raise AuthServiceError(
            "Unable to save your profile changes right now. Please try again."
        ) from exc

    return user


def change_user_password(
    user: User,
    *,
    current_password: str,
    new_password: str,
) -> User:
    """Verify current password, hash the new one, and rotate ``session_version``.

    Rotating ``session_version`` immediately invalidates all other active
    sessions and remember-me cookies for this user.
    """
    if not user.check_password(current_password):
        raise InvalidCredentialsError("Your current password is incorrect.")

    if user.check_password(new_password):
        raise AuthServiceError(
            "Your new password must be different from your current password."
        )

    user.set_password(new_password)
    user.increment_session_version()

    try:
        db.session.commit()
    except SQLAlchemyError as exc:
        db.session.rollback()
        logger.exception("Database error while changing password: %s", exc)
        raise AuthServiceError(
            "Unable to update your password right now. Please try again."
        ) from exc

    return user
