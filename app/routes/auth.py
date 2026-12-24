"""Authentication, profile, and password-management routes."""

from __future__ import annotations

from urllib.parse import urljoin, urlparse

from flask import (
    Blueprint,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user, login_required, login_user, logout_user

from app.forms.auth import (
    ChangePasswordForm,
    LoginForm,
    ProfileForm,
    RegistrationForm,
)
from app.models.user import normalize_email
from app.services.auth_service import (
    AuthServiceError,
    DuplicateEmailError,
    InactiveAccountError,
    InvalidCredentialsError,
    authenticate_user,
    change_user_password,
    register_user,
    update_user_profile,
)
from app.services.authorization import active_user_required, reject_tampered_user_id
from app.services.rate_limiter import login_rate_limiter

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


def _is_safe_redirect_url(target: str | None) -> bool:
    """Validate that a post-login redirect target stays strictly on this origin."""
    if not target:
        return False
    stripped = target.strip()
    if not stripped or not stripped.startswith("/") or stripped.startswith("//"):
        return False
    if "\\" in stripped or any(ord(ch) < 32 for ch in stripped):
        return False

    ref_url = urlparse(request.host_url)
    test_url = urlparse(urljoin(request.host_url, stripped))
    return test_url.scheme in ("http", "https") and ref_url.netloc == test_url.netloc


def _client_ip() -> str:
    """Return the client IP address for rate-limiting keys."""
    return (request.remote_addr or "unknown").strip()


def _reset_session_safely() -> None:
    """Clear session state and drop any cached CSRF token on ``flask.g``."""
    session.clear()
    csrf_field = current_app.config.get("WTF_CSRF_FIELD_NAME", "csrf_token")
    g.pop(csrf_field, None)


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Register a new taxpayer account."""
    if current_user.is_authenticated:
        return redirect(url_for("auth.profile"))

    form = RegistrationForm()
    if form.validate_on_submit():
        try:
            register_user(
                full_name=form.full_name.data or "",
                email=form.email.data or "",
                password=form.password.data or "",
            )
        except DuplicateEmailError as exc:
            flash(str(exc), "error")
            return render_template("auth/register.html", form=form), 409
        except AuthServiceError as exc:
            flash(str(exc), "error")
            return render_template("auth/register.html", form=form), 500

        flash("Your account has been created. Please sign in to continue.", "success")
        return redirect(url_for("auth.login"))

    status_code = 400 if request.method == "POST" else 200
    return render_template("auth/register.html", form=form), status_code


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Authenticate an existing user with brute-force protection and safe redirects."""
    if current_user.is_authenticated:
        return redirect(url_for("auth.profile"))

    form = LoginForm()
    next_url = request.args.get("next") or request.form.get("next")

    if form.validate_on_submit():
        email = normalize_email(form.email.data or "")
        ip = _client_ip()
        pair_key = f"login:{ip}:{email}"
        ip_key = f"login-ip:{ip}"

        max_attempts = int(current_app.config.get("LOGIN_RATE_LIMIT_MAX_ATTEMPTS", 5))
        ip_max_attempts = int(
            current_app.config.get("LOGIN_RATE_LIMIT_IP_MAX_ATTEMPTS", 20)
        )
        window_seconds = int(
            current_app.config.get("LOGIN_RATE_LIMIT_WINDOW_SECONDS", 300)
        )
        login_rate_limiter.max_attempts = max_attempts
        login_rate_limiter.window_seconds = window_seconds

        pair_limited, pair_retry = login_rate_limiter.is_limited(pair_key, max_attempts)
        ip_limited, ip_retry = login_rate_limiter.is_limited(ip_key, ip_max_attempts)

        if pair_limited or ip_limited:
            retry_after = max(pair_retry, ip_retry)
            flash(
                f"Too many failed sign-in attempts. Please wait {retry_after} seconds and try again.",
                "error",
            )
            return render_template("auth/login.html", form=form, next_url=next_url), 429

        try:
            user = authenticate_user(email, form.password.data or "")
        except InvalidCredentialsError:
            login_rate_limiter.record_failure(pair_key)
            login_rate_limiter.record_failure(ip_key)
            flash("Invalid email address or password.", "error")
            return render_template("auth/login.html", form=form, next_url=next_url), 401
        except InactiveAccountError as exc:
            flash(str(exc), "warning")
            return render_template("auth/login.html", form=form, next_url=next_url), 403

        login_rate_limiter.clear(pair_key)
        # Clear any pre-login session state before establishing the authenticated session.
        _reset_session_safely()
        login_user(user, remember=bool(form.remember_me.data))
        flash("Welcome back! You have signed in successfully.", "success")

        if _is_safe_redirect_url(next_url):
            return redirect(next_url)
        return redirect(url_for("auth.profile"))

    status_code = 400 if request.method == "POST" else 200
    return render_template("auth/login.html", form=form, next_url=next_url), status_code


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    """End the authenticated session safely (POST + CSRF protected)."""
    logout_user()
    _reset_session_safely()
    flash("You have been signed out securely.", "info")
    return redirect(url_for("main.index"))


@auth_bp.route("/profile", methods=["GET", "POST"])
@active_user_required
def profile():
    """View and update the authenticated user's own profile."""
    # Reject any attempt to supply a different user's identifier via query/form data.
    reject_tampered_user_id(request.args.get("user_id"))
    if request.method == "POST":
        reject_tampered_user_id(request.form.get("user_id"))
        reject_tampered_user_id(request.form.get("id"))

    form = ProfileForm(obj=current_user)
    if form.validate_on_submit():
        try:
            update_user_profile(
                current_user,
                full_name=form.full_name.data or "",
                date_of_birth=form.date_of_birth.data,
                phone_number=form.phone_number.data,
                residential_status=form.residential_status.data,
                employment_type=form.employment_type.data,
            )
        except AuthServiceError as exc:
            flash(str(exc), "error")
            return render_template("auth/profile.html", form=form), 500

        flash("Your profile has been updated successfully.", "success")
        return redirect(url_for("auth.profile"))

    status_code = 400 if request.method == "POST" else 200
    return render_template("auth/profile.html", form=form), status_code


@auth_bp.route("/change-password", methods=["GET", "POST"])
@active_user_required
def change_password():
    """Allow an authenticated user to change their password and rotate sessions."""
    form = ChangePasswordForm()
    if form.validate_on_submit():
        try:
            updated_user = change_user_password(
                current_user,
                current_password=form.current_password.data or "",
                new_password=form.new_password.data or "",
            )
        except InvalidCredentialsError as exc:
            flash(str(exc), "error")
            return render_template("auth/change_password.html", form=form), 400
        except AuthServiceError as exc:
            flash(str(exc), "error")
            return render_template("auth/change_password.html", form=form), 400

        # Refresh ONLY the current session with the new session_version.
        # All other devices/cookies are immediately invalidated.
        _reset_session_safely()
        login_user(updated_user, fresh=True)
        flash(
            "Password updated successfully. All other active sessions have been signed out.",
            "success",
        )
        return redirect(url_for("auth.profile"))

    status_code = 400 if request.method == "POST" else 200
    return render_template("auth/change_password.html", form=form), status_code


@auth_bp.route("/forgot-password", methods=["GET"])
def forgot_password():
    """Display an honest notice that automated password reset requires SMTP setup."""
    email_enabled = bool(current_app.config.get("PASSWORD_RESET_EMAIL_ENABLED", False))
    return render_template(
        "auth/forgot_password.html",
        email_enabled=email_enabled,
    )
