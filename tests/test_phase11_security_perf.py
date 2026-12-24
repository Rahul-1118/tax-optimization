"""Phase 11 security, integrity, tax-boundary, and query-performance tests."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

import pytest
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import event, text
from sqlalchemy.exc import IntegrityError

from app import create_app
from app.extensions import db
from app.models.chat import ChatConversation, ChatMessage
from app.models.deduction import Deduction
from app.models.income import (
    CapitalGain,
    HousePropertyIncome,
    OtherIncome,
    SalaryIncome,
)
from app.models.report import GeneratedReport
from app.models.tax import TaxCalculation
from app.models.user import User
from app.services.analytics_service import build_analytics_payload
from app.services.auth_service import register_user
from app.services.tax_engine import (
    CapitalGainRecordInput,
    DeductionInputs,
    OtherIncomeRecordInput,
    TaxInputBundle,
    TaxValidationError,
    TaxpayerProfile,
    calculate_regime_tax,
)
from app.services.tax_optimisation_service import build_optimisation_report

_CSRF_RE = re.compile(r'name="csrf_token"[^>]*value="([^"]+)"')
_META_CSRF_RE = re.compile(r'name="csrf-token"\s+content="([^"]+)"')


def _extract_csrf(client: FlaskClient, url: str) -> str:
    resp = client.get(url)
    body = resp.get_data(as_text=True)
    match = _CSRF_RE.search(body) or _META_CSRF_RE.search(body)
    assert match is not None, f"CSRF token not found on {url}"
    return match.group(1)


def _create_and_login(
    app: Flask,
    client: FlaskClient,
    email: str,
    full_name: str = "Phase 11 Tester",
    password: str = "Str0ng!Pass#2026",
) -> User:
    with app.app_context():
        user = register_user(full_name=full_name, email=email, password=password)
        user_id = user.id
    token = _extract_csrf(client, "/auth/login")
    resp = client.post(
        "/auth/login",
        data={"csrf_token": token, "email": email, "password": password},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    with app.app_context():
        return db.session.get(User, user_id)  # type: ignore[return-value]


def _profile(
    dob: date = date(1990, 6, 15),
    residential_status: str = "resident",
    employment_type: str = "salaried",
    fy: str = "2025-26",
) -> TaxpayerProfile:
    return TaxpayerProfile(
        full_name="Boundary Taxpayer",
        date_of_birth=dob,
        residential_status=residential_status,
        employment_type=employment_type,
        financial_year=fy,
    )


def _other_bundle(
    amount: str | int,
    *,
    category: str = "fixed_deposit_interest",
    dob: date = date(1990, 6, 15),
    capital_gains: tuple[CapitalGainRecordInput, ...] = (),
) -> TaxInputBundle:
    incomes = (
        (OtherIncomeRecordInput(category=category, amount=Decimal(str(amount))),)
        if Decimal(str(amount)) > 0
        else ()
    )
    return TaxInputBundle(
        profile=_profile(dob=dob),
        other_incomes=incomes,
        capital_gains=capital_gains,
    )


# ---------------------------------------------------------------------------
# 1. Security Headers, Cache-Control, Config & Error Safety
# ---------------------------------------------------------------------------


def test_security_headers_and_cache_control_policy(app: Flask, client: FlaskClient) -> None:
    resp = client.get("/")
    assert resp.status_code == 200
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "DENY"
    assert resp.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    perm = resp.headers.get("Permissions-Policy", "")
    assert "microphone=(self)" in perm
    assert "geolocation=()" in perm
    assert "camera=()" in perm

    csp = resp.headers.get("Content-Security-Policy", "")
    assert "default-src 'self'" in csp
    assert "object-src 'none'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "base-uri 'self'" in csp
    assert "script-src 'self' https://cdn.jsdelivr.net" in csp
    assert resp.headers.get("Cache-Control") == "no-store, private"

    # Authenticated private workspace route must also set no-store
    _create_and_login(app, client, "headers@example.com")
    dash = client.get("/dashboard")
    assert dash.status_code == 200
    assert dash.headers.get("Cache-Control") == "no-store, private"

    # Static assets should NOT be forced into no-store
    static_resp = client.get("/static/css/style.css")
    assert static_resp.status_code == 200
    assert static_resp.headers.get("Cache-Control") != "no-store, private"
    static_resp.close()


def test_production_config_security_defaults() -> None:
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app(config_object="production", config_overrides={"SECRET_KEY": None})

    prod_app = create_app(
        config_object="production",
        config_overrides={
            "SECRET_KEY": "a-very-long-production-only-test-secret-value-xyz",
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "LOG_TO_FILE": False,
        },
    )
    assert prod_app.debug is False
    assert prod_app.testing is False
    assert prod_app.config["SESSION_COOKIE_SECURE"] is True
    assert prod_app.config["REMEMBER_COOKIE_SECURE"] is True
    assert prod_app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert prod_app.config["SESSION_COOKIE_SAMESITE"] == "Lax"
    assert prod_app.config["WTF_CSRF_ENABLED"] is True
    # Dev-only showcase must be disabled in production
    res = prod_app.test_client().get("/design-system")
    assert res.status_code == 404
    with prod_app.app_context():
        db.session.remove()
        db.engine.dispose()


def test_error_handlers_never_leak_tracebacks_or_secrets(client: FlaskClient) -> None:
    secret_marker = "test-only-ephemeral-key-not-for-production"

    r404 = client.get("/does-not-exist-phase11")
    assert r404.status_code == 404
    body404 = r404.get_data(as_text=True)
    assert "Traceback (most recent call last)" not in body404
    assert secret_marker not in body404

    r405 = client.post("/health")
    assert r405.status_code == 405
    body405 = r405.get_data(as_text=True)
    assert "Traceback (most recent call last)" not in body405
    assert secret_marker not in body405

    # Missing CSRF token on state-changing endpoint returns safe 400
    r400 = client.post("/auth/logout", data={})
    assert r400.status_code == 400
    body400 = r400.get_data(as_text=True)
    assert "Traceback (most recent call last)" not in body400
    assert secret_marker not in body400


# ---------------------------------------------------------------------------
# 2. SQL Injection & XSS Escaping Verification
# ---------------------------------------------------------------------------


def test_sql_injection_payloads_safely_handled(app: Flask, client: FlaskClient) -> None:
    user = _create_and_login(app, client, "sqli@example.com")

    # Login endpoint SQLi attempt
    client.post(
        "/auth/logout",
        data={"csrf_token": _extract_csrf(client, "/dashboard")},
    )
    login_csrf = _extract_csrf(client, "/auth/login")
    bad_login = client.post(
        "/auth/login",
        data={
            "csrf_token": login_csrf,
            "email": "' OR '1'='1' --",
            "password": "' OR '1'='1",
        },
    )
    assert bad_login.status_code == 400
    assert "Invalid" in bad_login.get_data(as_text=True) or "email" in bad_login.get_data(as_text=True).lower()

    # Re-authenticate and test query parameters on income & reference search
    _create_and_login(app, client, "sqli2@example.com")
    sqli_payload = "2025-26' UNION SELECT password_hash FROM users --"
    r_inc = client.get(f"/income/?fy={sqli_payload}")
    assert r_inc.status_code == 200
    assert "scrypt:" not in r_inc.get_data(as_text=True)

    r_ref = client.get(f"/resources/reference?q={sqli_payload}")
    assert r_ref.status_code == 200
    assert "scrypt:" not in r_ref.get_data(as_text=True)

    with app.app_context():
        assert db.session.get(User, user.id) is not None


def test_reflected_and_stored_xss_escaped(app: Flask, client: FlaskClient) -> None:
    xss_payload = "<script>alert('xss-p11')</script>"
    _create_and_login(app, client, "xss@example.com", full_name=f"Safe {xss_payload}")

    # Stored XSS in profile name rendered on dashboard & profile
    dash_html = client.get("/dashboard").get_data(as_text=True)
    assert xss_payload not in dash_html
    assert "&lt;script&gt;alert(" in dash_html

    # Stored XSS in income description & deduction description
    inc_csrf = _extract_csrf(client, "/income/other")
    r_add_inc = client.post(
        "/income/other",
        data={
            "csrf_token": inc_csrf,
            "financial_year": "2025-26",
            "category": "savings_interest",
            "source_name": f"Bank {xss_payload}",
            "description": xss_payload,
            "amount": "15000",
        },
        follow_redirects=True,
    )
    assert r_add_inc.status_code == 200
    inc_body = r_add_inc.get_data(as_text=True)
    assert xss_payload not in inc_body
    assert "&lt;script&gt;" in inc_body

    ded_csrf = _extract_csrf(client, "/deductions/add")
    r_add_ded = client.post(
        "/deductions/add",
        data={
            "csrf_token": ded_csrf,
            "financial_year": "2025-26",
            "section": "80C",
            "deduction_category": "ppf",
            "amount_paid": "25000",
            "payment_date": "2025-07-01",
            "description": xss_payload,
        },
        follow_redirects=True,
    )
    assert r_add_ded.status_code == 200
    ded_body = r_add_ded.get_data(as_text=True)
    assert xss_payload not in ded_body

    # Reflected XSS in tax law reference search
    ref_resp = client.get("/resources/reference", query_string={"q": xss_payload})
    assert ref_resp.status_code == 200
    ref_body = ref_resp.get_data(as_text=True)
    assert xss_payload not in ref_body


# ---------------------------------------------------------------------------
# 3. Database Integrity, Foreign Keys, Cascade & Rollback Safety
# ---------------------------------------------------------------------------


def test_sqlite_foreign_keys_cascade_and_rollback(app: Flask) -> None:
    with app.app_context():
        fk_status = db.session.execute(text("PRAGMA foreign_keys")).scalar()
        assert fk_status == 1

        user = register_user(
            full_name="Cascade User",
            email="cascade@example.com",
            password="Str0ng!Pass#2026",
        )
        uid = user.id

        # Populate child rows across all modules
        sal = SalaryIncome(
            user_id=uid,
            financial_year="2025-26",
            basic_salary=Decimal("600000.00"),
            employer_name="Test Co",
        )
        oth = OtherIncome(
            user_id=uid,
            financial_year="2025-26",
            category="savings_interest",
            source_name="Bank",
            amount=Decimal("10000.00"),
        )
        hp = HousePropertyIncome(
            user_id=uid,
            financial_year="2025-26",
            property_description="Home",
            property_type="residential",
            ownership_share=Decimal("100.00"),
            property_usage="self_occupied",
            gross_annual_rent=Decimal("0.00"),
            municipal_taxes_paid=Decimal("0.00"),
            home_loan_interest=Decimal("0.00"),
        )
        cg = CapitalGain(
            user_id=uid,
            financial_year="2025-26",
            gain_type="ltcg",
            asset_category="listed_equity",
            asset_description="Shares",
            purchase_date=date(2022, 1, 1),
            sale_date=date(2025, 6, 1),
            purchase_value=Decimal("100000.00"),
            sale_value=Decimal("150000.00"),
            eligible_expenses=Decimal("0.00"),
        )
        ded = Deduction(
            user_id=uid,
            financial_year="2025-26",
            assessment_year="2026-27",
            section="80C",
            deduction_category="ppf",
            amount_paid=Decimal("50000.00"),
            eligible_amount=Decimal("50000.00"),
            payment_date=date(2025, 5, 1),
            claim_fingerprint="cascade-fp-001",
            description="PPF test",
        )
        conv = ChatConversation(user_id=uid, title="Test Conv", financial_year="2025-26")
        db.session.add_all([sal, oth, hp, cg, ded, conv])
        db.session.flush()
        msg = ChatMessage(conversation_id=conv.id, user_id=uid, role="user", content="Hello")
        rep = GeneratedReport(
            user_id=uid,
            title="Test PDF",
            financial_year="2025-26",
            assessment_year="2026-27",
            rules_version="FY2025-26-FA2025-v1.0",
            storage_key="phase11-missing-test-key.pdf",
            file_size_bytes=0,
        )
        calc = TaxCalculation(
            user_id=uid,
            financial_year="2025-26",
            assessment_year="2026-27",
            rules_version="FY2025-26-FA2025-v1.0",
            selected_regime="both",
            old_taxable_income=Decimal("0.00"),
            new_taxable_income=Decimal("0.00"),
            old_tax_liability=Decimal("0.00"),
            new_tax_liability=Decimal("0.00"),
            lower_tax_regime="equal",
            tax_difference=Decimal("0.00"),
            source_fingerprint="calc-fp-001",
            breakdown_json="{}",
        )
        db.session.add_all([msg, rep, calc])
        db.session.commit()

        # Deleting a conversation leaves user & income intact
        db.session.delete(conv)
        db.session.commit()
        assert ChatMessage.query.filter_by(conversation_id=conv.id).count() == 0
        assert SalaryIncome.query.filter_by(user_id=uid).count() == 1

        # Unique constraint violation rolls back cleanly without corrupting session
        dup_user = User(
            full_name="Dup",
            email="cascade@example.com",
            password_hash="scrypt:dummy",
        )
        db.session.add(dup_user)
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()
        assert User.query.filter_by(email="cascade@example.com").count() == 1

        # Deleting user cascades cleanly across all owned child records
        target = db.session.get(User, uid)
        assert target is not None
        db.session.delete(target)
        db.session.commit()

        for model in (
            SalaryIncome,
            OtherIncome,
            HousePropertyIncome,
            CapitalGain,
            Deduction,
            GeneratedReport,
            TaxCalculation,
        ):
            assert model.query.filter_by(user_id=uid).count() == 0


# ---------------------------------------------------------------------------
# 4. Tax Engine FY 2025–26 Boundary, Marginal Relief & Surcharge Caps
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("normal_income", "expected_slab_tax", "expected_final_tax"),
    [
        (0, Decimal("0.00"), Decimal("0.00")),
        (400_000, Decimal("0.00"), Decimal("0.00")),
        (800_000, Decimal("20000.00"), Decimal("0.00")),  # Full 87A rebate
        (1_200_000, Decimal("60000.00"), Decimal("0.00")),  # Exact 87A max rebate ₹60,000
        # Marginal relief: excess ₹10 < slab tax ₹60,001.50 → normal tax ₹10, cess ₹0.40 → ₹10
        (1_200_010, Decimal("60001.50"), Decimal("10.00")),
        # Marginal relief crossover: at ₹12,70,580 excess ₹70,580 < slab tax ₹70,587
        # Tax + 4% cess = 70,580 * 1.04 = 73,403.20 → 288B = ₹73,400
        (1_270_580, Decimal("70587.00"), Decimal("73400.00")),
        # Just past crossover: ₹12,70,590 slab tax ₹70,588.50 < excess ₹70,590 (no relief)
        # Tax + 4% cess = 70,588.50 * 1.04 = 73,412.04 → 288B = ₹73,410
        (1_270_590, Decimal("70588.50"), Decimal("73410.00")),
        (1_600_000, Decimal("120000.00"), Decimal("124800.00")),
        (2_000_000, Decimal("200000.00"), Decimal("208000.00")),
        (2_400_000, Decimal("300000.00"), Decimal("312000.00")),
    ],
)
def test_new_regime_exact_slab_and_87a_boundaries(
    normal_income: int,
    expected_slab_tax: Decimal,
    expected_final_tax: Decimal,
) -> None:
    res = calculate_regime_tax(_other_bundle(normal_income), "new")
    assert res.normal_slab_tax == expected_slab_tax
    assert res.final_tax_liability == expected_final_tax


def test_surcharge_thresholds_marginal_relief_and_caps() -> None:
    # Exactly ₹50L → 0% surcharge
    at_50l = calculate_regime_tax(_other_bundle(5_000_000), "new")
    assert at_50l.surcharge.applicable_rate_normal == Decimal("0")
    assert at_50l.surcharge.net_surcharge == Decimal("0.00")

    # ₹50,00,100 → 10% surcharge with marginal relief capping excess tax+surcharge at ₹100
    above_50l = calculate_regime_tax(_other_bundle(5_000_100), "new")
    assert above_50l.surcharge.applicable_rate_normal == Decimal("0.10")
    assert above_50l.surcharge.marginal_relief == Decimal("107933.00")
    assert above_50l.surcharge.net_surcharge == Decimal("70.00")
    assert above_50l.final_tax_liability == Decimal("1123300.00")

    # Above ₹5 Cr → New Regime caps surcharge at 25%, Old Regime uses 37%
    cg_112a = (
        CapitalGainRecordInput(
            asset_category="listed_equity",
            entered_gain_type="ltcg",
            purchase_date=date(2020, 1, 1),
            sale_date=date(2025, 6, 1),
            purchase_value=Decimal("100000"),
            sale_value=Decimal("1225000"),  # gain ₹11,25,000 → taxable ₹10,00,000 after ₹1.25L exempt
        ),
    )
    high_bundle = _other_bundle(55_000_000, capital_gains=cg_112a)
    new_high = calculate_regime_tax(high_bundle, "new")
    old_high = calculate_regime_tax(high_bundle, "old")
    assert new_high.surcharge.applicable_rate_normal == Decimal("0.25")
    assert new_high.surcharge.applicable_rate_capped == Decimal("0.15")
    assert old_high.surcharge.applicable_rate_normal == Decimal("0.37")
    assert old_high.surcharge.applicable_rate_capped == Decimal("0.15")


def test_negative_deduction_validation_raises() -> None:
    bad_bundle = TaxInputBundle(
        profile=_profile(),
        deductions=DeductionInputs(sec_80c=Decimal("-5000")),
    )
    with pytest.raises(TaxValidationError):
        calculate_regime_tax(bad_bundle, "old")


# ---------------------------------------------------------------------------
# 5. Query-Count Non-Regression & Read-Only Optimisation Check
# ---------------------------------------------------------------------------


def test_optimisation_and_analytics_query_counts_are_bounded(app: Flask) -> None:
    with app.app_context():
        user = register_user(
            full_name="Perf User",
            email="perf@example.com",
            password="Str0ng!Pass#2026",
        )
        db.session.add(
            SalaryIncome(
                user_id=user.id,
                financial_year="2025-26",
                basic_salary=Decimal("1200000.00"),
                hra=Decimal("240000.00"),
                special_allowance=Decimal("160000.00"),
            )
        )
        db.session.add(
            OtherIncome(
                user_id=user.id,
                financial_year="2025-26",
                category="savings_interest",
                source_name="Bank",
                amount=Decimal("20000.00"),
            )
        )
        db.session.commit()
        uid = user.id

        # Clear identity map & count SELECT statements
        statements: list[str] = []

        def _count(_conn, _cursor, statement, _params, _ctx, _executemany):  # type: ignore[no-untyped-def]
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)

        event.listen(db.engine, "before_cursor_execute", _count)
        try:
            refreshed = db.session.get(User, uid)
            assert refreshed is not None
            opt = build_optimisation_report(refreshed, "2025-26")
            opt_queries = len(statements)
            statements.clear()

            payload = build_analytics_payload(refreshed, "2025-26")
            analytics_queries = len(statements)
        finally:
            event.remove(db.engine, "before_cursor_execute", _count)

        # Redundant bundle re-queries were eliminated; expect tight query bounds
        assert opt_queries <= 12, f"Too many SELECT queries in optimisation report: {opt_queries}"
        assert analytics_queries <= 20, f"Too many SELECT queries in analytics payload: {analytics_queries}"
        assert opt.baseline.new_result.final_tax_liability == Decimal(payload["summary_cards"]["new_tax_liability"])
        # Confirm read-only: no persisted TaxCalculation or Deduction rows created
        assert TaxCalculation.query.filter_by(user_id=uid).count() == 0
        assert Deduction.query.filter_by(user_id=uid).count() == 0
