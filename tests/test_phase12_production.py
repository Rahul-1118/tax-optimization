"""Phase 12 production-readiness, staging config, HSTS, backup/restore & health tests."""

from __future__ import annotations

import importlib
import os
import sys
from decimal import Decimal
from pathlib import Path

import pytest
from werkzeug.middleware.proxy_fix import ProxyFix

from app import create_app
from app.config import _normalize_database_url
from app.extensions import db
from app.models.income import SalaryIncome
from app.services.auth_service import register_user
from scripts.db_backup import (
    backup_sqlite,
    prune_old_backups,
    restore_and_verify,
    verify_sqlite_integrity,
)

_STRONG_TEST_SECRET = "phase12-isolated-unit-test-secret-value-not-for-prod-123456"


def test_staging_and_production_configs_and_hsts() -> None:
    for env_name in ("staging", "production"):
        with pytest.raises(RuntimeError, match="SECRET_KEY"):
            create_app(env_name, {"SECRET_KEY": None})
        with pytest.raises(RuntimeError, match="placeholder"):
            create_app(env_name, {"SECRET_KEY": "replace-with-a-secure-random-hex-string"})

        app = create_app(
            env_name,
            {
                "SECRET_KEY": _STRONG_TEST_SECRET,
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                "LOG_TO_FILE": False,
                "TRUST_PROXY_COUNT": 1,
            },
        )
        assert app.debug is False
        assert app.testing is False
        assert app.config["ENV_NAME"] == env_name
        assert app.config["SESSION_COOKIE_SECURE"] is True
        assert app.config["REMEMBER_COOKIE_SECURE"] is True
        assert app.config["ENABLE_HSTS"] is True
        assert app.config["PREFERRED_URL_SCHEME"] == "https"
        assert isinstance(app.wsgi_app, ProxyFix)

        resp = app.test_client().get("/health")
        assert resp.status_code == 200
        assert "max-age=31536000" in resp.headers.get("Strict-Transport-Security", "")
        data = resp.get_json()
        assert data["status"] == "ok"
        assert data["database"] == "ok"
        assert data["environment"] == env_name
        assert data["rules_version"] == "FY2025-26-FA2025-v1.0"
        assert isinstance(data["ollama_configured"], bool)
        # Never leak credentials or database URIs in /health
        raw = resp.get_data(as_text=True)
        assert _STRONG_TEST_SECRET not in raw
        assert "sqlite:" not in raw

        with app.app_context():
            db.session.remove()
            db.engine.dispose()


def test_production_blocks_debug_mode() -> None:
    with pytest.raises(RuntimeError, match="DEBUG"):
        create_app(
            "production",
            {
                "SECRET_KEY": _STRONG_TEST_SECRET,
                "DEBUG": True,
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                "LOG_TO_FILE": False,
            },
        )


def test_postgres_url_normalization() -> None:
    assert (
        _normalize_database_url("postgres://user:pass@db.example:5432/tax")
        == "postgresql+psycopg://user:pass@db.example:5432/tax"
    )
    assert (
        _normalize_database_url("postgresql+psycopg://u:p@h/db")
        == "postgresql+psycopg://u:p@h/db"
    )
    assert _normalize_database_url("sqlite:///instance/test.db") == "sqlite:///instance/test.db"
    assert _normalize_database_url(None) is None


def test_sqlite_backup_restore_verify_and_tamper_detection(tmp_path: Path) -> None:
    src_db = tmp_path / "src.db"
    backup_dir = tmp_path / "backups"
    restored_db = tmp_path / "restored.db"

    app = create_app(
        "testing",
        {
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{src_db.resolve().as_posix()}",
            "REPORTS_DIR": str(tmp_path / "reports"),
        },
    )
    with app.app_context():
        user = register_user(
            full_name="Backup Test User",
            email="backup@example.com",
            password="Str0ng!Pass#2026",
        )
        db.session.add(
            SalaryIncome(
                user_id=user.id,
                financial_year="2025-26",
                basic_salary=Decimal("900000.00"),
                employer_name="Acme India",
            )
        )
        db.session.commit()
        db.session.remove()
        db.engine.dispose()

    # 1. Online backup + integrity verification + SHA-256 sidecar
    bkp_path = backup_dir / "tax_planner_20261223_000001Z.db"
    bkp_result = backup_sqlite(src_db, bkp_path)
    assert bkp_result["verification"]["ok"] is True
    assert bkp_result["verification"]["tables"]["users"] == 1
    assert bkp_result["verification"]["tables"]["salary_incomes"] == 1
    assert bkp_path.with_suffix(".db.sha256").exists()

    # 2. Restore to a separate target DB and confirm row counts preserved
    rst_result = restore_and_verify(bkp_path, restored_db)
    assert rst_result["checksum_verified"] is True
    assert rst_result["verification"]["ok"] is True
    assert rst_result["verification"]["tables"]["salary_incomes"] == 1

    # 3. Refuse accidental overwrite without force=True
    with pytest.raises(FileExistsError):
        restore_and_verify(bkp_path, restored_db)

    # 4. Verify standalone integrity helper
    standalone = verify_sqlite_integrity(restored_db)
    assert standalone["ok"] is True
    assert standalone["foreign_key_violations"] == 0

    # 5. Tamper detection via SHA-256 checksum mismatch
    tampered = backup_dir / "tax_planner_tampered.db"
    tampered.write_bytes(bkp_path.read_bytes() + b"corrupt")
    tampered.with_suffix(".db.sha256").write_text(
        f"{bkp_result['sha256']}  {tampered.name}\n", encoding="utf-8"
    )
    with pytest.raises(RuntimeError, match="checksum mismatch"):
        restore_and_verify(tampered, tmp_path / "should_not_exist.db")
    assert not (tmp_path / "should_not_exist.db").exists()

    # 6. Retention pruning removes oldest timestamped backups
    older = backup_dir / "tax_planner_20261201_000000Z.db"
    older.write_bytes(b"old")
    older.with_suffix(".db.sha256").write_text("dummy\n", encoding="utf-8")
    os.utime(older, (1700000000, 1700000000))
    removed = prune_old_backups(backup_dir, keep_last=2)
    assert isinstance(removed, list)
    assert not older.exists()


def test_wsgi_entrypoint_and_gitignore_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FLASK_ENV", "testing")
    sys.modules.pop("wsgi", None)
    wsgi_mod = importlib.import_module("wsgi")
    assert wsgi_mod.app is not None
    assert wsgi_mod.app.config["ENV_NAME"] == "testing"
    with wsgi_mod.app.app_context():
        db.session.remove()
        db.engine.dispose()

    gitignore_text = Path(".gitignore").read_text(encoding="utf-8")
    for pattern in (".env", "instance/*", "backups/", "*.db", "*.key", "*.pem"):
        assert pattern in gitignore_text
