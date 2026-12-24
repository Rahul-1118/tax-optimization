"""Indian Tax Library routes (browse, search, detail, bookmarks & admin-only CRUD)."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from functools import wraps
from typing import Any, Callable
from urllib.parse import urlparse

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user

from app.extensions import db
from app.models.library import (
    LIBRARY_CATEGORY_CHOICES,
    VERIFICATION_STATUS_CHOICES,
    TaxResource,
    VALID_LIBRARY_CATEGORIES,
    VALID_VERIFICATION_STATUSES,
)
from app.services.authorization import active_user_required
from app.services.library_service import (
    get_distinct_organisations,
    get_user_bookmarked_ids,
    get_user_recent_resources,
    record_resource_view,
    reindex_library_cache,
    search_library_resources,
    toggle_bookmark,
)

library_bp = Blueprint("library", __name__, url_prefix="/library")

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slugify(title: str) -> str:
    base = _SLUG_RE.sub("-", title.lower()).strip("-")[:90] or "resource"
    candidate = base
    counter = 1
    while TaxResource.query.filter_by(slug=candidate).first() is not None:
        counter += 1
        candidate = f"{base}-{counter}"
    return candidate


def _is_safe_https_url(raw_url: str) -> bool:
    parsed = urlparse((raw_url or "").strip())
    return parsed.scheme in {"https", "http"} and bool(parsed.netloc)


def admin_required(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Restrict Library content administration strictly to admin users."""

    @wraps(fn)
    @active_user_required
    def _wrapped(*args: Any, **kwargs: Any) -> Any:
        if not bool(getattr(current_user, "is_admin", False)):
            abort(403)
        return fn(*args, **kwargs)

    return _wrapped


@library_bp.route("/", methods=["GET"])
@active_user_required
def index():
    """Browse, search, and filter the Indian Tax Library."""
    query = (request.args.get("q") or "").strip()
    category = (request.args.get("category") or "").strip()
    applicable_fy = (request.args.get("fy") or "").strip()
    organisation = (request.args.get("org") or "").strip()
    status = (request.args.get("status") or "").strip()
    only_saved = request.args.get("saved") == "1"

    resources = search_library_resources(
        query=query,
        category=category,
        applicable_fy=applicable_fy,
        organisation=organisation,
        status=status,
    )
    bookmarked_ids = get_user_bookmarked_ids(current_user.id)
    if only_saved:
        resources = [r for r in resources if r.id in bookmarked_ids]

    recent = get_user_recent_resources(current_user.id, limit=5)
    organisations = get_distinct_organisations()
    return render_template(
        "library/index.html",
        resources=resources,
        categories=LIBRARY_CATEGORY_CHOICES,
        statuses=VERIFICATION_STATUS_CHOICES,
        organisations=organisations,
        bookmarked_ids=bookmarked_ids,
        recent_resources=recent,
        filters={
            "q": query,
            "category": category,
            "fy": applicable_fy,
            "org": organisation,
            "status": status,
            "saved": only_saved,
        },
    )


@library_bp.route("/<int:resource_id>", methods=["GET"])
@active_user_required
def detail(resource_id: int):
    """Display full metadata, legal applicability, and official source link."""
    res = db.session.get(TaxResource, resource_id)
    if res is None:
        abort(404)
    if res.verification_status == "archived" and not bool(getattr(current_user, "is_admin", False)):
        abort(404)

    record_resource_view(current_user.id, res.id)
    bookmarked_ids = get_user_bookmarked_ids(current_user.id)
    related = (
        TaxResource.query.filter(
            TaxResource.category == res.category,
            TaxResource.id != res.id,
            TaxResource.verification_status != "archived",
        )
        .limit(4)
        .all()
    )
    return render_template(
        "library/detail.html",
        resource=res,
        is_bookmarked=res.id in bookmarked_ids,
        related=related,
    )


@library_bp.route("/<int:resource_id>/bookmark", methods=["POST"])
@active_user_required
def bookmark_toggle(resource_id: int):
    """Toggle a personal bookmark on a Library resource."""
    res = db.session.get(TaxResource, resource_id)
    if res is None:
        abort(404)
    saved = toggle_bookmark(current_user.id, res.id)
    if request.is_json:
        return jsonify({"ok": True, "bookmarked": saved})
    flash("Added to bookmarks." if saved else "Removed from bookmarks.", "success")
    return redirect(request.referrer or url_for("library.detail", resource_id=resource_id))


@library_bp.route("/admin", methods=["GET", "POST"])
@admin_required
def admin_manage():
    """Admin-only Library resource manager (add / verify / archive / re-index)."""
    if request.method == "POST":
        title = (request.form.get("title") or "").strip()[:220]
        category = (request.form.get("category") or "").strip()
        organisation = (request.form.get("organisation") or "").strip()[:160]
        description = (request.form.get("description") or "").strip()
        content_summary = (request.form.get("content_summary") or "").strip() or None
        tax_section = (request.form.get("tax_section") or "").strip()[:120] or None
        applicable_fy = (request.form.get("applicable_fy") or "2025-26").strip()[:32]
        legal_framework = (request.form.get("legal_framework") or "Income-tax Act, 1961").strip()[:80]
        resource_type = (request.form.get("resource_type") or "Reference").strip()[:60]
        source_url = (request.form.get("source_url") or "").strip()[:500]
        reference_number = (request.form.get("reference_number") or "").strip()[:100] or None

        if not title or not organisation or not description or category not in VALID_LIBRARY_CATEGORIES:
            flash("Please complete all required resource fields with a valid category.", "error")
        elif not _is_safe_https_url(source_url):
            flash("Source URL must be a valid HTTP/HTTPS link.", "error")
        else:
            # Newly added resources ALWAYS start as pending_verification (never auto-verified).
            rec = TaxResource(
                slug=_slugify(title),
                category=category,
                title=title,
                organisation=organisation,
                description=description,
                content_summary=content_summary,
                tax_section=tax_section,
                applicable_fy=applicable_fy,
                legal_framework=legal_framework,
                resource_type=resource_type,
                source_url=source_url,
                reference_number=reference_number,
                verification_status="pending_verification",
                is_official=False,
            )
            db.session.add(rec)
            db.session.commit()
            flash("Resource added as Pending Verification. Review and verify explicitly.", "success")
            return redirect(url_for("library.admin_manage"))

    resources = search_library_resources(include_archived=True)
    return render_template(
        "library/admin.html",
        resources=resources,
        categories=LIBRARY_CATEGORY_CHOICES,
        statuses=VERIFICATION_STATUS_CHOICES,
    )


@library_bp.route("/admin/<int:resource_id>/status", methods=["POST"])
@admin_required
def admin_update_status(resource_id: int):
    """Explicitly update verification status (verified_official / outdated / archived)."""
    rec = db.session.get(TaxResource, resource_id)
    if rec is None:
        abort(404)
    new_status = (request.form.get("verification_status") or "").strip()
    if new_status not in VALID_VERIFICATION_STATUSES:
        flash("Invalid verification status.", "error")
        return redirect(url_for("library.admin_manage"))

    rec.verification_status = new_status
    if new_status == "verified_official":
        rec.last_checked_at = datetime.now(timezone.utc)
        rec.is_official = True
    db.session.commit()
    flash(f"Updated '{rec.title}' to {rec.status_label}.", "success")
    return redirect(url_for("library.admin_manage"))


@library_bp.route("/admin/reindex", methods=["POST"])
@admin_required
def admin_reindex():
    """Re-index the active Library RAG retrieval pool."""
    result = reindex_library_cache()
    flash(
        f"Knowledge base re-indexed (version {result['index_version']}, "
        f"{result['indexed_resources']} active resources).",
        "success",
    )
    return redirect(url_for("library.admin_manage"))
