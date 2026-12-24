"""Blueprint registration package for HTTP route modules."""

from __future__ import annotations

from flask import Flask

from app.routes.assistant_routes import assistant_bp
from app.routes.auth import auth_bp
from app.routes.deduction_routes import deduction_bp
from app.routes.income import income_bp
from app.routes.library_routes import library_bp
from app.routes.main import main_bp
from app.routes.reports_routes import reports_bp
from app.routes.tax_routes import tax_bp
from app.routes.workspace_routes import workspace_bp


def register_blueprints(app: Flask) -> None:
    """Register all application blueprints on the given Flask app."""
    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(income_bp)
    app.register_blueprint(deduction_bp)
    app.register_blueprint(tax_bp)
    app.register_blueprint(assistant_bp)
    app.register_blueprint(library_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(workspace_bp)


__all__ = [
    "register_blueprints",
    "main_bp",
    "auth_bp",
    "income_bp",
    "deduction_bp",
    "tax_bp",
    "assistant_bp",
    "library_bp",
    "reports_bp",
    "workspace_bp",
]
