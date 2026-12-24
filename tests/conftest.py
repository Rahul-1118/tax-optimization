"""Shared pytest fixtures using an isolated temporary SQLite database."""

from __future__ import annotations

from pathlib import Path
from typing import Generator

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.extensions import db
from app.services.rate_limiter import login_rate_limiter


@pytest.fixture()
def app(tmp_path: Path) -> Generator[Flask, None, None]:
    """Create a fresh Flask application backed by a temporary SQLite database.

    Does NOT hold a shared app_context open during test execution so that
    every test-client request runs with a clean, isolated ``flask.g`` just
    like production HTTP requests.
    """
    login_rate_limiter.reset_all()
    test_db_path = tmp_path / "test_tax_planner.db"
    test_reports_dir = tmp_path / "reports"
    application = create_app(
        config_object="testing",
        config_overrides={
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{test_db_path.resolve().as_posix()}",
            "REPORTS_DIR": str(test_reports_dir),
        },
    )

    yield application

    with application.app_context():
        db.session.remove()
        db.drop_all()
        db.engine.dispose()
    login_rate_limiter.reset_all()


@pytest.fixture()
def client(app: Flask) -> FlaskClient:
    """Return a Flask test client bound to the isolated test application."""
    return app.test_client()
