"""Reusable authorisation and resource-ownership helpers.

Every user-owned record introduced in Phase 3+ (income entries, deductions,
tax scenarios, AI analyses, PDF reports) MUST verify ownership through these
helpers so users can never read, modify, or delete another user's records by
tampering with URLs, IDs, or request parameters.
"""

from __future__ import annotations

from functools import wraps
from typing import Any, Callable, TypeVar

from flask import abort
from flask_login import current_user, login_required

F = TypeVar("F", bound=Callable[..., Any])


def ensure_owner(resource_owner_id: int | None, acting_user_id: int | None = None) -> None:
    """Abort with HTTP 403 if the acting user does not own the resource.

    Args:
        resource_owner_id: Primary key of the user who owns the target record.
        acting_user_id: Optional explicit acting user ID; defaults to
            ``current_user.id`` when authenticated.
    """
    resolved_user_id = acting_user_id
    if resolved_user_id is None:
        if not current_user.is_authenticated:
            abort(401)
        resolved_user_id = current_user.id

    if resource_owner_id is None or int(resource_owner_id) != int(resolved_user_id):
        abort(403)


def active_user_required(view_func: F) -> F:
    """Ensure the request is made by an authenticated AND active user."""

    @wraps(view_func)
    @login_required
    def _wrapped(*args: Any, **kwargs: Any) -> Any:
        if not getattr(current_user, "is_active", False):
            abort(403)
        return view_func(*args, **kwargs)

    return _wrapped  # type: ignore[return-value]


def reject_tampered_user_id(submitted_user_id: str | int | None) -> None:
    """Abort with HTTP 403 if a request attempts to target a different user ID.

    Useful on self-service endpoints (such as ``/auth/profile``) that always
    operate on ``current_user`` and do not accept external user identifiers.
    """
    if submitted_user_id is None or str(submitted_user_id).strip() == "":
        return
    if not current_user.is_authenticated:
        abort(401)
    try:
        target_id = int(str(submitted_user_id).strip())
    except ValueError:
        abort(400)
    if target_id != int(current_user.id):
        abort(403)
