"""Primary application routes for Phase 1 foundation verification."""

from __future__ import annotations

from typing import Any

from flask import Blueprint, abort, current_app, jsonify, render_template, send_from_directory
from pathlib import Path
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db

main_bp = Blueprint("main", __name__)


@main_bp.route("/favicon.ico", methods=["GET"])
def favicon():
    """Serve the geometric SVG brand mark cleanly so /favicon.ico never 404/500s."""
    images_dir = Path(current_app.static_folder or "") / "images"
    return send_from_directory(images_dir, "logo-mark.svg", mimetype="image/svg+xml")


@main_bp.route("/", methods=["GET"])
def index() -> str:
    """Render the clean landing page."""
    return render_template("index.html")


@main_bp.route("/design-system", methods=["GET"])
def design_system_showcase() -> str:
    """Development-only UI component showcase (returns 404 in production)."""
    if not (current_app.debug or current_app.testing):
        abort(404)
    return render_template("design_system.html")


@main_bp.route("/health", methods=["GET"])
def health_check() -> tuple[Any, int]:
    """Return a lightweight readiness check confirming app and database status.

    Never exposes connection strings, credentials, or internal stack traces.
    """
    db_status = "ok"
    http_status = 200
    try:
        db.session.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        current_app.logger.error("Health check database query failed: %s", exc)
        db_status = "unavailable"
        http_status = 503

    payload = {
        "status": "ok" if http_status == 200 else "degraded",
        "database": db_status,
        "environment": current_app.config.get("ENV_NAME"),
        "rules_version": "FY2025-26-FA2025-v1.0",
        "ollama_configured": bool(
            current_app.config.get("OLLAMA_BASE_URL")
            and current_app.config.get("OLLAMA_MODEL")
        ),
    }
    return jsonify(payload), http_status
