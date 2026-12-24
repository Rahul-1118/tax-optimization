"""Comprehensive Phase 2 tests for authentication, profile, password, and security."""

from __future__ import annotations

import re
from datetime import date, timedelta

import pytest
from flask import Flask
from flask.testing import FlaskClient
from werkzeug.exceptions import Forbidden, Unauthorized

from app.extensions import db
from app.models.user import User
from app.services.auth_service import register_user
from app.services.authorization import ensure_owner


_CSRF_RE = re.compile(r'name="csrf_token"[^>]*value="([^"]+)"')
_META_CSRF_RE = re.compile(r'name="csrf-token"\s+content="([^"]+)"')


def _extract_csrf(client: FlaskClient, url: str) -> str:
    """Fetch a GET page and extract the active CSRF token."""
    resp = client.get(url)
    body = resp.get_data(as_text=True)
    match = _CSRF_RE.search(body) or _META_CSRF_RE.search(body)
    assert match is not None, f"CSRF token not found on {url}"
    return match.group(1)


def _create_user(
    app: Flask,
    full_name: str = "Aarav Sharma",
    email: str = "aarav@example.com",
    password: str = "StrongPass@123",
    is_active: bool = True,
) -> dict[str, object]:
    with app.app_context():
        user = register_user(full_name=full_name, email=email, password=password)
        if not is_active:
            user.is_active = False
            db.session.commit()
        return {"id": user.id, "email": user.email, "full_name": user.full_name}


def _login_client(
    client: FlaskClient,
    email: str = "aarav@example.com",
    password: str = "StrongPass@123",
    remember_me: bool = False,
    next_url: str | None = None,
):
    token = _extract_csrf(client, "/auth/login")
    data = {
        "csrf_token": token,
        "email": email,
        "password": password,
    }
    if remember_me:
        data["remember_me"] = "y"
    path = f"/auth/login?next={next_url}" if next_url else "/auth/login"
    return client.post(path, data=data, follow_redirects=False)


# ---------------------------------------------------------------------------
# Registration tests
# ---------------------------------------------------------------------------


def test_registration_success_and_email_normalisation(
    app: Flask, client: FlaskClient
) -> None:
    token = _extract_csrf(client, "/auth/register")
    resp = client.post(
        "/auth/register",
        data={
            "csrf_token": token,
            "full_name": "  Priya Nair  ",
            "email": "  Priya.Nair@Example.COM  ",
            "password": "TaxPlan@2026",
            "confirm_password": "TaxPlan@2026",
            "accept_terms": "y",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/auth/login")

    with app.app_context():
        user = User.query.filter_by(email="priya.nair@example.com").first()
        assert user is not None
        assert user.full_name == "Priya Nair"
        assert user.is_active is True
        assert user.password_hash != "TaxPlan@2026"
        assert user.check_password("TaxPlan@2026") is True


def test_registration_invalid_email(app: Flask, client: FlaskClient) -> None:
    token = _extract_csrf(client, "/auth/register")
    resp = client.post(
        "/auth/register",
        data={
            "csrf_token": token,
            "full_name": "Priya Nair",
            "email": "not-an-email",
            "password": "TaxPlan@2026",
            "confirm_password": "TaxPlan@2026",
            "accept_terms": "y",
        },
    )
    assert resp.status_code == 400
    assert "valid email address" in resp.get_data(as_text=True).lower()
    with app.app_context():
        assert User.query.count() == 0


def test_registration_missing_required_fields(client: FlaskClient) -> None:
    token = _extract_csrf(client, "/auth/register")
    resp = client.post("/auth/register", data={"csrf_token": token})
    assert resp.status_code == 400
    body = resp.get_data(as_text=True)
    assert "Full name is required." in body
    assert "Email address is required." in body
    assert "Password is required." in body
    assert "Terms and Conditions" in body


def test_registration_weak_password(app: Flask, client: FlaskClient) -> None:
    token = _extract_csrf(client, "/auth/register")
    resp = client.post(
        "/auth/register",
        data={
            "csrf_token": token,
            "full_name": "Priya Nair",
            "email": "priya@example.com",
            "password": "weak",
            "confirm_password": "weak",
            "accept_terms": "y",
        },
    )
    assert resp.status_code == 400
    assert "at least 8 characters" in resp.get_data(as_text=True)
    with app.app_context():
        assert User.query.count() == 0


def test_registration_password_mismatch(client: FlaskClient) -> None:
    token = _extract_csrf(client, "/auth/register")
    resp = client.post(
        "/auth/register",
        data={
            "csrf_token": token,
            "full_name": "Priya Nair",
            "email": "priya@example.com",
            "password": "TaxPlan@2026",
            "confirm_password": "Different@2026",
            "accept_terms": "y",
        },
    )
    assert resp.status_code == 400
    assert "Passwords do not match." in resp.get_data(as_text=True)


def test_registration_duplicate_email_case_insensitive(
    app: Flask, client: FlaskClient
) -> None:
    _create_user(app, email="aarav@example.com")
    token = _extract_csrf(client, "/auth/register")
    resp = client.post(
        "/auth/register",
        data={
            "csrf_token": token,
            "full_name": "Duplicate User",
            "email": "AARAV@EXAMPLE.COM",
            "password": "TaxPlan@2026",
            "confirm_password": "TaxPlan@2026",
            "accept_terms": "y",
        },
    )
    assert resp.status_code == 409
    assert "already exists" in resp.get_data(as_text=True)
    with app.app_context():
        assert User.query.count() == 1


# ---------------------------------------------------------------------------
# Login & Logout tests
# ---------------------------------------------------------------------------


def test_login_success_and_logout_flow(app: Flask, client: FlaskClient) -> None:
    _create_user(app)
    resp = _login_client(client)
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/auth/profile")

    profile_resp = client.get("/auth/profile")
    assert profile_resp.status_code == 200
    assert "Aarav Sharma" in profile_resp.get_data(as_text=True)

    # Logout via POST + CSRF
    logout_token = _extract_csrf(client, "/auth/profile")
    logout_resp = client.post(
        "/auth/logout",
        data={"csrf_token": logout_token},
        follow_redirects=False,
    )
    assert logout_resp.status_code == 302
    assert logout_resp.headers["Location"].endswith("/")

    # Confirm protected route redirects after logout
    after_resp = client.get("/auth/profile", follow_redirects=False)
    assert after_resp.status_code == 302
    assert "/auth/login" in after_resp.headers["Location"]


def test_login_incorrect_credentials_and_unknown_email(
    app: Flask, client: FlaskClient
) -> None:
    _create_user(app)
    wrong_pw = _login_client(client, password="WrongPassword@1")
    assert wrong_pw.status_code == 401
    assert "Invalid email address or password." in wrong_pw.get_data(as_text=True)

    unknown = _login_client(client, email="nobody@example.com", password="WrongPassword@1")
    assert unknown.status_code == 401
    # Identical message prevents account enumeration.
    assert "Invalid email address or password." in unknown.get_data(as_text=True)


def test_login_inactive_user_blocked(app: Flask, client: FlaskClient) -> None:
    _create_user(app, email="inactive@example.com", is_active=False)
    resp = _login_client(client, email="inactive@example.com")
    assert resp.status_code == 403
    assert "inactive" in resp.get_data(as_text=True).lower()

    profile_resp = client.get("/auth/profile", follow_redirects=False)
    assert profile_resp.status_code == 302
    assert "/auth/login" in profile_resp.headers["Location"]


def test_login_blocks_unsafe_external_redirect(app: Flask, client: FlaskClient) -> None:
    _create_user(app)
    resp = _login_client(client, next_url="https://evil.example/phish")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/auth/profile")


def test_login_rate_limiting_triggers_after_max_attempts(
    app: Flask, client: FlaskClient
) -> None:
    _create_user(app)
    app.config["LOGIN_RATE_LIMIT_MAX_ATTEMPTS"] = 3
    for _ in range(3):
        resp = _login_client(client, password="WrongPassword@1")
        assert resp.status_code == 401

    blocked = _login_client(client, password="StrongPass@123")
    assert blocked.status_code == 429
    assert "Too many failed sign-in attempts" in blocked.get_data(as_text=True)


def test_logout_get_not_allowed(app: Flask, client: FlaskClient) -> None:
    _create_user(app)
    _login_client(client)
    resp = client.get("/auth/logout")
    assert resp.status_code == 405


# ---------------------------------------------------------------------------
# Profile management & isolation tests
# ---------------------------------------------------------------------------


def test_profile_view_and_update(app: Flask, client: FlaskClient) -> None:
    _create_user(app)
    _login_client(client)

    token = _extract_csrf(client, "/auth/profile")
    resp = client.post(
        "/auth/profile",
        data={
            "csrf_token": token,
            "full_name": "Aarav K. Sharma",
            "date_of_birth": "1994-05-15",
            "phone_number": "+91 98765 43210",
            "residential_status": "rnor",
            "employment_type": "professional",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert "updated successfully" in resp.get_data(as_text=True)

    with app.app_context():
        user = User.query.filter_by(email="aarav@example.com").first()
        assert user is not None
        assert user.full_name == "Aarav K. Sharma"
        assert user.date_of_birth == date(1994, 5, 15)
        assert user.phone_number == "+91 98765 43210"
        assert user.residential_status == "rnor"
        assert user.employment_type == "professional"


def test_profile_rejects_invalid_data(app: Flask, client: FlaskClient) -> None:
    _create_user(app)
    _login_client(client)
    future_date = (date.today() + timedelta(days=30)).isoformat()

    token = _extract_csrf(client, "/auth/profile")
    resp = client.post(
        "/auth/profile",
        data={
            "csrf_token": token,
            "full_name": "Aarav Sharma",
            "date_of_birth": future_date,
            "phone_number": "abc-invalid",
            "residential_status": "invalid_status",
            "employment_type": "salaried",
        },
    )
    assert resp.status_code == 400
    body = resp.get_data(as_text=True)
    assert "future" in body.lower()
    assert "phone number" in body.lower()


def test_profile_blocks_access_to_another_users_id(
    app: Flask, client: FlaskClient
) -> None:
    user_a = _create_user(app, full_name="User A", email="a@example.com")
    user_b = _create_user(app, full_name="User B", email="b@example.com")
    _login_client(client, email=str(user_a["email"]))

    # Query-string tampering rejected
    get_resp = client.get(f"/auth/profile?user_id={user_b['id']}")
    assert get_resp.status_code == 403

    # POST form tampering rejected
    token = _extract_csrf(client, "/auth/profile")
    post_resp = client.post(
        "/auth/profile",
        data={
            "csrf_token": token,
            "user_id": str(user_b["id"]),
            "full_name": "Hacked Name",
            "residential_status": "resident",
            "employment_type": "salaried",
        },
    )
    assert post_resp.status_code == 403

    with app.app_context():
        refreshed_b = db.session.get(User, user_b["id"])
        assert refreshed_b is not None
        assert refreshed_b.full_name == "User B"


# ---------------------------------------------------------------------------
# Password management tests
# ---------------------------------------------------------------------------


def test_password_hashing_and_verification(app: Flask) -> None:
    info = _create_user(app, password="UniqueTax@2026")
    with app.app_context():
        user = db.session.get(User, info["id"])
        assert user is not None
        assert user.password_hash != "UniqueTax@2026"
        assert user.password_hash.startswith(("scrypt:", "pbkdf2:"))
        assert user.check_password("UniqueTax@2026") is True
        assert user.check_password("WrongTax@2026") is False


def test_password_change_invalidates_other_sessions(app: Flask) -> None:
    _create_user(app, email="sessiontest@example.com", password="OldPass@123")
    client_one = app.test_client()
    client_two = app.test_client()

    assert _login_client(client_one, "sessiontest@example.com", "OldPass@123").status_code == 302
    assert _login_client(client_two, "sessiontest@example.com", "OldPass@123").status_code == 302

    # Client one changes password
    token = _extract_csrf(client_one, "/auth/change-password")
    resp = client_one.post(
        "/auth/change-password",
        data={
            "csrf_token": token,
            "current_password": "OldPass@123",
            "new_password": "NewStrong@456",
            "confirm_new_password": "NewStrong@456",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 302

    # Client one remains authenticated with rotated session_version
    assert client_one.get("/auth/profile").status_code == 200

    # Client two's old session is immediately invalidated
    client_two_resp = client_two.get("/auth/profile", follow_redirects=False)
    assert client_two_resp.status_code == 302
    assert "/auth/login" in client_two_resp.headers["Location"]

    # Old password fails; new password works
    client_three = app.test_client()
    assert _login_client(client_three, "sessiontest@example.com", "OldPass@123").status_code == 401
    assert _login_client(client_three, "sessiontest@example.com", "NewStrong@456").status_code == 302


def test_password_change_incorrect_current_and_mismatch(
    app: Flask, client: FlaskClient
) -> None:
    _create_user(app, password="Current@123")
    _login_client(client, password="Current@123")

    token = _extract_csrf(client, "/auth/change-password")
    wrong_current = client.post(
        "/auth/change-password",
        data={
            "csrf_token": token,
            "current_password": "Wrong@123",
            "new_password": "NewStrong@456",
            "confirm_new_password": "NewStrong@456",
        },
    )
    assert wrong_current.status_code == 400
    assert "current password is incorrect" in wrong_current.get_data(as_text=True).lower()

    mismatch = client.post(
        "/auth/change-password",
        data={
            "csrf_token": token,
            "current_password": "Current@123",
            "new_password": "NewStrong@456",
            "confirm_new_password": "Different@789",
        },
    )
    assert mismatch.status_code == 400
    assert "do not match" in mismatch.get_data(as_text=True).lower()


def test_forgot_password_safely_disabled_without_smtp(client: FlaskClient) -> None:
    resp = client.get("/auth/forgot-password")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "disabled" in body.lower()
    assert "smtp" in body.lower()
    assert "never displays password-reset tokens" in body.lower()


# ---------------------------------------------------------------------------
# Security & authorisation helper tests
# ---------------------------------------------------------------------------


def test_csrf_protection_enforced_on_auth_forms(
    app: Flask, client: FlaskClient
) -> None:
    _create_user(app)
    resp = client.post(
        "/auth/login",
        data={"email": "aarav@example.com", "password": "StrongPass@123"},
    )
    assert resp.status_code == 400

    _login_client(client)
    logout_no_csrf = client.post("/auth/logout")
    assert logout_no_csrf.status_code == 400


def test_unauthenticated_access_redirects_to_login(client: FlaskClient) -> None:
    for path in ("/auth/profile", "/auth/change-password"):
        resp = client.get(path, follow_redirects=False)
        assert resp.status_code == 302
        assert "/auth/login" in resp.headers["Location"]


def test_ensure_owner_helper_enforces_user_data_isolation(app: Flask) -> None:
    user_a = _create_user(app, full_name="Owner A", email="owner.a@example.com")
    user_b = _create_user(app, full_name="Owner B", email="owner.b@example.com")

    with app.test_request_context():
        # Unauthenticated without explicit acting_user_id -> 401
        with pytest.raises(Unauthorized):
            ensure_owner(int(user_a["id"]))

        # Matching owner passes silently
        ensure_owner(int(user_a["id"]), acting_user_id=int(user_a["id"]))

        # Mismatched owner raises 403 Forbidden
        with pytest.raises(Forbidden):
            ensure_owner(int(user_b["id"]), acting_user_id=int(user_a["id"]))
