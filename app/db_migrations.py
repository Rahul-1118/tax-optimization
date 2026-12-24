"""Non-destructive schema migration helpers for SQLite deployments.

Ensures existing databases gain newly introduced columns or indexes safely
without dropping tables or altering existing user records.
"""

from __future__ import annotations

import logging
from sqlalchemy import Engine, inspect, text

logger = logging.getLogger(__name__)


def ensure_users_schema(engine: Engine) -> None:
    """Safely add Phase 2 columns/indexes if an older ``users`` table exists."""
    inspector = inspect(engine)
    if not inspector.has_table("users"):
        return

    existing_columns = {col["name"] for col in inspector.get_columns("users")}

    # Safe additive column upgrades only.
    additive_columns: dict[str, str] = {
        "session_version": "INTEGER NOT NULL DEFAULT 1",
        "is_admin": "BOOLEAN NOT NULL DEFAULT 0",
    }

    with engine.begin() as connection:
        for column_name, ddl in additive_columns.items():
            if column_name not in existing_columns:
                connection.execute(
                    text(f"ALTER TABLE users ADD COLUMN {column_name} {ddl}")
                )
                logger.info("Added missing column 'users.%s'.", column_name)

        # Ensure helpful non-destructive indexes exist.
        connection.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_users_active_status "
                "ON users (is_active, residential_status)"
            )
        )
