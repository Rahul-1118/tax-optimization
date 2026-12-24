# Phase 11 — Complete Testing, Security Audit & Performance Optimisation Report

**Application:** AI-Powered Indian Tax Planning and Optimisation System  
**Financial Year Scope:** FY 2025–26 / AY 2026–27 (Rules version `FY2025-26-FA2025-v1.0`)  
**Environment:** Windows 11, PowerShell 5.1, Python 3.14.5 (`.venv`), Flask 3.1.3, SQLite, ReportLab 4.5.1, Chart.js (CDN)  
**Audit Date:** 2026-12-23  

> **Scope & Honesty Notice:** This document reports only checks, static scans, benchmarks, and automated `pytest` tests actually executed inside this workspace. It does **not** claim third-party penetration-testing certification, WCAG certification, live multi-browser verification, or automated CVE database scanning (see Section 8 for checks not run in this offline sandbox).

---

## 1. Executive Summary

- **Automated Test Suite:** **110 passed, 0 failed, 0 skipped, 0 warnings** in **31.21s** across 11 test modules (`pytest`).
- **Live Database (`instance/tax_planner.db`):** Intact, **204,800 bytes**, **10 tables**, **0 fake/test rows**, `PRAGMA foreign_keys = 1` enforced on SQLAlchemy connections.
- **Dependencies (`pip check`):** `No broken requirements found.` (24 installed packages, Python 3.14.5 compatible).
- **Static Risky-Pattern Scans:** Zero unsafe HTML sinks (`|safe`, `innerHTML`, `document.write`) in templates; single parameterized allowlist DDL statement in `app/db_migrations.py` (no user input).
- **Security Hardening Applied:** Added `Content-Security-Policy`, `Cache-Control: no-store, private` on non-`/static/` routes, and updated `Permissions-Policy` to `microphone=(self)` so browser Web Speech input works without opening camera or geolocation.
- **Performance Optimisation Applied:** Eliminated redundant bundle re-queries in `app/services/tax_optimisation_service.py` (**−35.3% latency**) and replaced 16 per-FY trend queries with 4 single-pass queries in `app/services/analytics_service.py` (**−42.5% latency**).

---

## 2. Prioritised Security Findings & Remediations

| ID | Severity | Finding | Status | Location / Notes |
| --- | --- | --- | --- | --- |
| SEC-01 | **Medium** | No `Content-Security-Policy` header was emitted by Flask responses. | **Fixed** | `app/__init__.py` — added CSP (`default-src 'self'`, `object-src 'none'`, `frame-ancestors 'none'`, `base-uri 'self'`, scoped allowlist for `cdn.jsdelivr.net` & Google Fonts). Verified in `test_security_headers_and_cache_control_policy`. |
| SEC-02 | **Medium** | Dynamic/private financial responses lacked explicit `Cache-Control: no-store, private`, allowing browser/proxy caching of tax figures. | **Fixed** | `app/__init__.py` — attaches `Cache-Control: no-store, private` to all non-`/static/` responses while keeping `/static/*` cacheable. |
| SEC-03 | **Low** | `Permissions-Policy` restricted all devices unconditionally, potentially blocking the optional browser Web Speech microphone button in AI Tax Assistant. | **Fixed** | `app/__init__.py` — changed to `geolocation=(), microphone=(self), camera=()`. |
| SEC-04 | **Low** | `style-src` in CSP currently includes `'unsafe-inline'` to support minor inline SVG/style attributes used by Chart.js and templates. | **Accepted (Tracked)** | Consider nonce-based inline styles in a future hardening phase if removing inline attributes. |
| SEC-05 | **Low** | In-memory `SlidingWindowRateLimiter` protects single-process deployments only; multi-worker production deployments need shared storage (e.g., Redis). | **Open (Deployment Note)** | `app/services/rate_limiter.py`. Documented for Phase 12 / production deployment. |
| SEC-06 | **Informational** | Frontend loads Chart.js (`cdn.jsdelivr.net`) and Inter (`fonts.googleapis.com`) externally with no SRI hash yet. | **Open (Phase 12 Option)** | Self-hosting Chart.js/fonts or adding SRI hashes would remove external CDN dependency and tighten CSP. |
| SEC-07 | **Informational** | External dependencies not implemented in this offline repo: SMTP (password reset disabled at `/auth/forgot-password`), OCR backend (`/documents/scanner` uploads disabled), and live Ollama daemon. | **Documented (Not Faked)** | All three fail safely without faking tokens, OCR output, or AI calculations. |
| SEC-08 | **Informational** | No offline CVE database scanner (e.g., `pip-audit` / `safety`) could query vulnerability advisories in the network-isolated sandbox. | **Not Run** | Run `pip-audit` in a networked CI/developer shell before production release. |

### Static Code & Template Security Scan Results

- **Python risky patterns** (`eval`, `exec`, `subprocess`, `os.system`, `pickle`, `shell=True`, `Markup`, `render_template_string`, `text(f`): **1 match** — `app/db_migrations.py:32`, executing DDL over a hardcoded allowlist dictionary (`{"session_version": "INTEGER NOT NULL DEFAULT 1"}`) with zero user input.
- **Templates / JS unsafe HTML patterns** (`|safe`, `innerHTML`, `document.write`): **0 template matches**. AI responses in `app/static/js/assistant.js` use escaped safe rendering.
- **OWASP Automated Coverage (verified via `pytest`):**
  - **Injection:** SQLi payloads rejected/parameterized on `/auth/login` (HTTP `400`), `/income/?fy=`, and `/resources/reference?q=`.
  - **XSS:** Stored XSS escaped in profile name, income source/description, deduction description; reflected XSS escaped in `/resources/reference?q=`.
  - **CSRF:** Enabled globally (`WTF_CSRF_ENABLED = True`), missing token returns safe `400`; `GET /auth/logout` returns `405`.
  - **Broken Access Control / IDOR:** Cross-user ownership enforcement verified across profile, income records, deductions, saved tax calculations, AI conversations/messages, and PDF reports/downloads (`ensure_owner`, `reject_tampered_user_id`).
  - **Auth & Sessions:** `scrypt` password hashing, `session_version` invalidation on password change, inactive user blocking, open-redirect blocking, login rate limiting, `SESSION_COOKIE_HTTPONLY = True`, `SESSION_COOKIE_SAMESITE = 'Lax'`, and `SESSION_COOKIE_SECURE = True` / `REMEMBER_COOKIE_SECURE = True` in `ProductionConfig`.
  - **Path Traversal & File Safety:** Report downloads served from `io.BytesIO` using UUID storage keys in `instance/reports/` outside `static/`; traversal blocked in `test_path_traversal_blocked`.
  - **Error Safety:** Custom `400`, `403`, `404`, `405`, and `500` responses verified free of Python tracebacks and `SECRET_KEY` values.

---

## 3. Tax Calculation Accuracy Verification (FY 2025–26 / AY 2026–27)

All calculations run strictly in the deterministic, DB-free Python `Decimal` engine (`app/services/tax_engine/`). No AI model or JavaScript calculates tax liability.

### Selected Boundary & Edge-Case Verification Matrix (`tests/test_phase11_security_perf.py` & `tests/test_tax_engine.py`)

| Scenario (Other Normal Income, Resident <60) | Expected Slab Tax (₹) | Expected Final Tax incl. 4% Cess & Sec 288B (₹) | Actual (₹) | Diff |
| --- | ---: | ---: | ---: | ---: |
| Zero income | 0.00 | 0.00 | 0.00 | 0 |
| New Regime — ₹4,00,000 (top of 0% slab) | 0.00 | 0.00 | 0.00 | 0 |
| New Regime — ₹8,00,000 (top of 5% slab, full 87A rebate) | 20,000.00 | 0.00 | 0.00 | 0 |
| New Regime — ₹12,00,000 (exact ₹60,000 max 87A rebate) | 60,000.00 | 0.00 | 0.00 | 0 |
| New Regime — ₹12,00,010 (87A marginal relief: tax capped at ₹10 + cess) | 60,001.50 | 10.00 | 10.00 | 0 |
| New Regime — ₹12,70,580 (last ₹10 multiple inside marginal relief) | 70,587.00 | 73,400.00 | 73,400.00 | 0 |
| New Regime — ₹12,70,590 (first ₹10 multiple past marginal relief) | 70,588.50 | 73,410.00 | 73,410.00 | 0 |
| New Regime — ₹16,00,000 (top of 15% slab) | 1,20,000.00 | 1,24,800.00 | 1,24,800.00 | 0 |
| New Regime — ₹20,00,000 (top of 20% slab) | 2,00,000.00 | 2,08,000.00 | 2,08,000.00 | 0 |
| New Regime — ₹24,00,000 (top of 25% slab) | 3,00,000.00 | 3,12,000.00 | 3,12,000.00 | 0 |
| New Regime — ₹50,00,000 (0% surcharge threshold) | 10,80,000.00 | 11,23,200.00 | 11,23,200.00 | 0 |
| New Regime — ₹50,00,100 (10% surcharge + ₹1,07,933 marginal relief) | 10,80,030.00 | 11,23,300.00 | 11,23,300.00 | 0 |
| ₹5.5 Cr normal + ₹10L taxable LTCG u/s 112A (New 25% vs Old 37% normal cap, 15% special cap) | Verified caps | Verified caps | Match | 0 |
| Negative deduction input (`sec_80c = -5000`) | `TaxValidationError` | `TaxValidationError` | Raised | 0 |

Additional verified rules in `tests/test_tax_engine.py` & `tests/test_deductions.py`: Section 288A/288B rounding, CBDT Circular No. 28/2016 (1 April birthday rule), non-resident 87A exclusion, Old Regime senior/super-senior slabs, STCG 111A / LTCG 112A / 50AA debt MF rules, house property loss caps, agricultural partial integration, 80CCE/80CCD(1B)/80CCD(2)/80D/80E/80G/80TTA/80TTB/80U/80DD/24(b)/HRA limits, and unsupported FY rejection.

---

## 4. Performance Benchmarks & Optimisations

Measured locally with `scratch/bench_phase11.py` (50 iterations average for optimisation/analytics; single cold call for PDF) against an isolated temporary SQLite database on Windows 11 / Python 3.14.5:

| Operation | Baseline (ms) | Post-Optimisation (ms) | Change | Change Made |
| --- | ---: | ---: | ---: | --- |
| `build_optimisation_report` (avg of 50) | 13.63 | **8.82** | **−35.3%** | Reused `dataclasses.replace(base_bundle, deductions=...)` instead of re-querying DB up to 4× per call (`app/services/tax_optimisation_service.py`). |
| `build_analytics_payload` (avg of 50) | 24.21 | **13.93** | **−42.5%** | Replaced `4 FYs × 4 tables = 16` trend queries with 4 single-pass user-scoped queries grouped in Python (`app/services/analytics_service.py`). |
| PDF generation (single sample) | 54.43 | 84.61 | Single-call variance | Unchanged (`10,898 bytes` identical PDF output; cold ReportLab/font cache variance on single invocation). |

- **Query-Count Non-Regression Assertions (`test_optimisation_and_analytics_query_counts_are_bounded`):**
  - `build_optimisation_report`: bounded to `<= 12` SELECT queries (read-only; creates 0 persisted rows).
  - `build_analytics_payload`: bounded to `<= 20` SELECT queries.
- **Static Asset Footprint:** **`86,507 bytes` (~84.5 KB)** total across all CSS, JS, and SVG files in `app/static/` (largest files: `components.css` 20,807 B, `assistant.js` 17,903 B, `layout.css` 9,148 B).

---

## 5. Database Integrity Verification

- **Live DB Path:** `instance/tax_planner.db` (`204,800 bytes`)
- **Foreign Keys:** `PRAGMA foreign_keys = 1` confirmed.
- **Row Counts (zero synthetic/test data in live DB):**
  - `users`: 0, `salary_incomes`: 0, `other_incomes`: 0, `house_property_incomes`: 0, `capital_gains`: 0, `deductions`: 0, `tax_calculations`: 0, `chat_conversations`: 0, `chat_messages`: 0, `generated_reports`: 0.
- **Cascade & Rollback Tests (`test_sqlite_foreign_keys_cascade_and_rollback`):**
  - `ChatMessage.user_id` `NOT NULL` constraint verified.
  - Deleting a `ChatConversation` cascades to `ChatMessage` while leaving user & income intact.
  - Duplicate email `IntegrityError` rolls back cleanly without corrupting the SQLAlchemy session.
  - Deleting a `User` cascades across all 7 owned child tables cleanly.

---

## 6. Dependency & Python 3.14 Compatibility

`pip check` output: **`No broken requirements found.`**

| Package | Version | Role |
| --- | --- | --- |
| Python | 3.14.5 | Runtime (`.venv`) |
| Flask | 3.1.3 | Web framework |
| Flask-Login | 0.6.3 | Session authentication |
| Flask-SQLAlchemy | 3.1.1 | ORM integration |
| Flask-WTF | 1.3.0 | CSRF & forms |
| SQLAlchemy | 2.1.10 | Database layer |
| Werkzeug | 3.1.9 | WSGI, `scrypt` hashing |
| WTForms | 3.3.2 | Server-side form validation |
| Jinja2 | 3.1.6 | Auto-escaping template engine |
| MarkupSafe | 3.0.4 | HTML escaping |
| itsdangerous | 2.2.0 | Signed session tokens |
| python-dotenv | 1.2.4 | `.env` loading |
| reportlab | 4.5.1 | PDF generation |
| pillow | 13.0.0 | ReportLab imaging |
| charset-normalizer | 3.5.3 | Encoding detection |
| pytest | 9.2.0 | Test runner |
| blinker / click / colorama / iniconfig / packaging / pluggy / Pygments / typing_extensions / pip | 1.9.0 / 8.5.1 / 0.4.6 / 2.3.1 / 26.4 / 1.7.0 / 2.21.1 / 4.16.0 / 26.1.1 | Standard transitive / tooling dependencies |

---

## 7. Automated Test Suite Results (All 11 Modules)

Command: `.venv\Scripts\python.exe -m pytest`  
Result: **`110 passed in 31.21s`** (**0 failed, 0 skipped, 0 warnings**)

1. `tests/test_foundation.py`
2. `tests/test_auth.py`
3. `tests/test_income.py`
4. `tests/test_tax_engine.py`
5. `tests/test_deductions.py`
6. `tests/test_assistant.py`
7. `tests/test_reports.py`
8. `tests/test_design_system.py`
9. `tests/test_phase9_workspace.py`
10. `tests/test_phase10_responsive_a11y.py`
11. `tests/test_phase11_security_perf.py` *(19 new tests added in Phase 11)*

---

## 8. Checks Not Run in This Sandbox (Manual Follow-Up Recommended)

The following items require tools, browsers, credentials, or network access unavailable in this headless sandbox and were **not** claimed as passed:

- Live multi-browser visual/interactive testing (Chrome, Edge, Firefox, Safari) and mobile hardware testing (iOS/Android touch keyboards, Web Speech mic permissions).
- Lighthouse performance / accessibility audits and `axe-core` automated DOM scans.
- Screen-reader testing (NVDA, VoiceOver, TalkBack).
- Networked dependency vulnerability scanning (`pip-audit` / GitHub Dependabot).
- Third-party dynamic penetration testing (OWASP ZAP / Burp Suite).
- Live Ollama LLM end-to-end prompt/response testing (local daemon not reachable from sandbox; all provider paths tested via unit/integration mocks).
- OCR document-upload security testing (OCR backend is intentionally not implemented yet).
- SMTP email password-reset delivery testing (SMTP not configured; feature safely disabled).
