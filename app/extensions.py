"""Centralised Flask extension instances.

Extensions are instantiated here without binding to a specific app instance
so they can be safely initialised inside the application factory pattern
without circular imports.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from flask_login import LoginManager
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import event
from sqlalchemy.engine import Engine

db = SQLAlchemy()
login_manager = LoginManager()
csrf = CSRFProtect()

_sqlite_fk_registered = False


def enable_sqlite_foreign_keys() -> None:
    """Register a one-time SQLAlchemy connect hook enabling SQLite foreign keys.

    SQLite disables foreign-key constraint enforcement by default on every new
    connection. This listener executes ``PRAGMA foreign_keys = ON`` whenever a
    new ``sqlite3.Connection`` is opened.
    """
    global _sqlite_fk_registered
    if _sqlite_fk_registered:
        return

    @event.listens_for(Engine, "connect")
    def _set_sqlite_pragma(dbapi_connection: Any, _connection_record: Any) -> None:
        if isinstance(dbapi_connection, sqlite3.Connection):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.close()

    _sqlite_fk_registered = True


def init_extensions(app: Any) -> None:
    """Initialise all Flask extensions on the provided application instance."""
    enable_sqlite_foreign_keys()
    db.init_app(app)
    csrf.init_app(app)

    login_manager.init_app(app)
    login_manager.session_protection = "strong"
    login_manager.login_view = "auth.login"
    login_manager.refresh_view = "auth.login"
    login_manager.login_message = "Please sign in to access this page."
    login_manager.login_message_category = "warning"

    @login_manager.user_loader
    def _load_user(user_token: str) -> Any:
        """Load an active user only when the session token version still matches."""
        from app.models.user import User

        if not user_token or ":" not in user_token:
            return None

        raw_id, raw_version = user_token.split(":", 1)
        try:
            user_id = int(raw_id)
            token_version = int(raw_version)
        except ValueError:
            return None

        user = db.session.get(User, user_id)
        if user is None or not user.is_active:
            return None
        if user.session_version != token_version:
            return None
        return user
