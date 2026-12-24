# Complete Project Technology Stack Identification & Evaluation Report

**Project:** AI-Powered Indian Tax Planning and Optimisation System (**ArthaLedger**)  
**Target Financial Year:** FY 2025–26 / AY 2026–27 (Rules version: `FY2025-26-FA2025-v1.0`)  
**Repository:** `https://github.com/Rahul-1118/tax-optimization` (branch `main`, commit `f64b91f`)  
**Inspection Date:** 24 December 2026  
**Audit Type:** Strictly read-only inspection & documentation (no source code modified, no packages installed, no secrets exposed).

> **Honesty & Verification Notice:** Every technology, version, table, route, and test result below was verified directly from actual project files, the active `.venv` environment, or freshly executed commands. Planned or unimplemented technologies (e.g., Groq, OpenAI, React, PostgreSQL live server, dense vector DB, OCR backend, SMTP) are explicitly marked **NOT IMPLEMENTED**. Evaluation marks in Section 8 are **preliminary engineering estimates** based on inspected source code and automated test evidence — not official academic grading.

---

## 1. Environment Setup & Project Configuration (Weight: 10%)

### Programming Environment
- **Operating System:** Windows 11 (verified `platform win32`).
- **Python Version:** **`Python 3.14.5`** (verified via `.venv\Scripts\python.exe --version`).
- **Virtual Environment:** Python built-in `venv` located at `.venv/` (git-ignored).
- **Package Manager:** `pip 26.1.1`.
- **Dependency Files:**
  - `requirements.txt` — core runtime & testing dependencies (7 direct packages, 24 total installed).
  - `requirements-prod.txt` — optional production WSGI / PostgreSQL driver templates (`waitress`, `gunicorn`, commented `psycopg[binary]`) — **NOT installed in `.venv`**.
- **Version Control:** `git 2.56.0.windows.1`, initialized on branch `main`, pushed to GitHub (`origin`), with `.gitignore` excluding `.env`, `.venv/`, `instance/*`, `backups/`, `*.db`, `*.log`, `*.key`, `*.pem`.

### Backend Environment & Configuration
- **Web Framework:** `Flask 3.1.3` using the **Application Factory Pattern** (`create_app()` in `app/__init__.py`).
- **Entry Points:** `run.py` (development only, `debug=True`), `wsgi.py` (production WSGI entrypoint — Waitress/Gunicorn compatible).
- **Configuration Classes (`app/config.py`):** Four environment classes — `DevelopmentConfig`, `TestingConfig`, `StagingConfig`, `ProductionConfig`.
- **Environment Variable Loading:** `python-dotenv 1.2.4` (`load_dotenv(override=False)` invoked **before** importing `app.config` in `app/__init__.py`).
- **`.env` Variable Names Present Locally** *(values intentionally never printed)*:
  - `FLASK_ENV`
  - `OLLAMA_BASE_URL`
  - `OLLAMA_MODEL`
  - `OLLAMA_TIMEOUT_SECONDS`
  - Additional supported optional vars documented in `.env.example`: `SECRET_KEY`, `DATABASE_URL`, `REPORTS_DIR`, `WSGI_*`, `PORT`, `ENABLE_HSTS`, `TRUST_PROXY_COUNT`, `PREFERRED_URL_SCHEME`, `SESSION_LIFETIME_MINUTES`, `LOG_LEVEL`, `LOG_TO_FILE`, `LOGIN_RATE_LIMIT_*`, `PASSWORD_RESET_EMAIL_ENABLED`, `CHAT_RATE_LIMIT_*`, `CHAT_MAX_MESSAGE_LENGTH`.

### AI API Configuration (Verified)
- **Groq API:** **NOT IMPLEMENTED** (no `groq` package, no SDK import, no API key or URL anywhere in the codebase).
- **OpenAI / Anthropic / LangChain:** **NOT IMPLEMENTED**.
- **Ollama (ACTUALLY IMPLEMENTED):**
  - **Integration:** Direct REST API calls using Python standard-library **`urllib.request`** + `json` inside `app/services/ai/provider.py` (`OllamaProvider` implementing the `AIProvider` `Protocol`).
  - **Configured Local Model:** **`qwen2.5:1.5b`** (`Q4_K_M`, 32,768 context length, ~986 MB GGUF — verified live via `GET /api/tags`).
  - **Endpoint:** Configured via `OLLAMA_BASE_URL` and `OLLAMA_MODEL` (defaults in `app/config.py`: `http://127.0.0.1:11434`, `llama3.2`; overridden in local `.env` to `qwen2.5:1.5b`, timeout `120s`).
  - **Streaming & Error Handling:** `check_health()` probes `GET /api/tags`; `generate_reply()` sends `POST /api/chat` (`stream: False`); `stream_reply()` streams real NDJSON chunks (`stream: True`). Handles `unavailable`, `model_missing` (lists installed local models), `timeout`, and `bad_response` gracefully with verified FY 2025–26 offline fallback.

### Database Initialisation
- **Engine:** **SQLite** (Python built-in `sqlite3`) stored at `instance/tax_planner.db`.
- **ORM:** `Flask-SQLAlchemy 3.1.1` / `SQLAlchemy 2.1.10`.
- **Initialisation:** `_init_database()` in `app/__init__.py` executes `db.create_all()`, runs additive non-destructive SQLite upgrades via `app/db_migrations.py` (`ensure_users_schema`), and idempotently seeds the Indian Tax Library (`seed_default_library_resources`).
- **Foreign Keys:** Enforced on every SQLite connection via SQLAlchemy `@event.listens_for(Engine, "connect")` executing `PRAGMA foreign_keys=ON;` in `app/extensions.py`.
- **Verified Live DB Status:** `scripts/db_backup.py verify instance/tax_planner.db` → **`Integrity OK: True | Tables: 14 | FK issues: 0`**.

---

## 2. Backend & Tax Calculation Engine (Weight: 25%)

### Backend Architecture
- **Language & Core:** Python `3.14.5`, Flask `3.1.3` with **9 modular Blueprints** (`main`, `auth`, `income`, `deductions`, `tax`, `assistant`, `library`, `reports`, `workspace`).
- **ORM & Data Access:** SQLAlchemy `2.1.10` declarative mapped models (`Mapped[]`, `mapped_column()`), parameterized queries, `Numeric(14, 2, asdecimal=True)` for all monetary fields.
- **Form Validation:** `Flask-WTF 1.3.0` + `WTForms 3.3.2` (`app/forms/auth.py`, `income.py`, `deduction.py`) with `SelectChoice` wrappers and server-side Decimal/date/range checks.
- **JSON & Streaming APIs:** Flask `jsonify()`, `Response(stream_with_context(...), mimetype="text/event-stream")` for SSE streaming.
- **Financial Libraries:** Python standard-library **`decimal.Decimal`** (`ROUND_HALF_UP` / Section 288A & 288B rounding) — **no `float`, `numpy`, or `pandas` used inside the tax calculation engine**.

### Tax Calculation Engine (`app/services/tax_engine/` — 100% DB-free & Deterministic)
| Component | Module / Function | Verified Implementation |
| --- | --- | --- |
| Rules Configuration | `tax_rules.py` (`FY_2025_26_RULES`) | FY 2025–26 / AY 2026–27 Finance Act 2025 slabs, thresholds, rates, special rates, surcharge tiers |
| Validation & Age Rules | `validators.py` (`determine_age_on_fy_end`, `determine_age_category`) | CBDT Circular 28/2016 (1 Apr birthday rule), residential status, non-negative validation |
| Income Heads | `income_calculator.py` (`compute_income_heads`) | Salary (std deduction ₹75k New / ₹50k Old), HP (SO loss cap ₹2L Old / ₹0 New), Other, Family Pension, Agri partial integration, CG (111A 20%, 112A 12.5% >₹1.25L, 112 12.5%, 50AA slab) |
| Progressive Slabs | `slab_calculator.py` (`calculate_slab_tax`) | New 0–30% (₹4L steps, all ages) & Old age-aware (<60, 60–79, 80+) |
| Section 87A Rebate | `rebate_calculator.py` (`calculate_rebate_87a`) | Resident-only; New ₹60k max ≤₹12L + marginal relief; Old ₹12.5k max ≤₹5L; never applied to 111A/112/112A |
| Surcharge & Relief | `surcharge_calculator.py` (`calculate_surcharge`) | 10%/15%/25%/37% tiers (25% cap New), 15% cap on 111A/112/112A & dividends, marginal relief |
| Cess | `cess_calculator.py` (`calculate_cess`) | 4% Health & Education Cess |
| Rounding | `rounding.py` (`round_paise`, `round_to_nearest_ten`) | Sections 288A (taxable income) & 288B (final tax) nearest-₹10 rounding |
| Orchestrator | `calculator.py` (`calculate_regime_tax`) | 16-step auditable `RegimeTaxResult` dataclass |
| Deductions & Optimisation | `app/services/eligibility_service.py`, `deduction_service.py`, `tax_optimisation_service.py` | 80C/CCC/CCD(1)/80CCE (₹1.5L), 80CCD(1B) (₹50k), 80CCD(2) (10%/14%), 80D, 80E, 80G, 80TTA/80TTB, 80U/80DD, 24(b) ref, HRA 10(13A), SHA-256 `claim_fingerprint` duplicate prevention |
| Regime Comparison & Snapshots | `app/services/tax_comparison_service.py` | Bridges DB records to pure engine; stores `TaxCalculation` with SHA-256 `source_fingerprint` stale detection |

### Calculation Limitations (Documented Honestly)
- Targets **FY 2025–26 / AY 2026–27** (Income-tax Act, 1961). Income-tax Act, 2025 (effective 1 Apr 2026) is tracked in the Library, not yet implemented as a separate calculation rule module.
- Complex business/profession taxation (presumptive 44AD/44ADA, audit, depreciation), AMT, DTAA, clubbing of income, carry-forward losses, and pre-23 Jul 2024 property indexation comparison are **flagged/unsupported**, not silently guessed.

### Representative API Endpoints (All Verified)
| Route | Methods | Auth / CSRF | Purpose |
| --- | --- | --- | --- |
| `/health` | `GET` | Public | JSON health (`status`, `database`, `environment`, `rules_version`, `ollama_configured`) |
| `/tax/api/simulate` | `POST` | Login + CSRF | Non-mutating What-If tax simulator JSON API |
| `/reports/api/analytics` | `GET` | Login | Complete Chart.js analytics JSON payload |
| `/reports/api/income`, `/deductions`, `/comparison`, `/insights`, `/history` | `GET` | Login | Scoped chart & report history JSON APIs |
| `/assistant/status`, `/tools` | `GET` | Login | Safe Ollama readiness & read-only tool catalog JSON |
| `/assistant/conversations` | `GET`, `POST` | Login + CSRF | Search & create user-owned chat threads |
| `/assistant/conversations/<id>/stream` | `POST` | Login + CSRF | Real SSE token stream from Ollama |
| `/assistant/conversations/<id>/regenerate` | `POST` | Login + CSRF | Re-stream last assistant reply |
| `/assistant/conversations/<id>/clear` | `POST` | Login + CSRF | Clear messages in thread |
| `/assistant/conversations/<id>/messages` | `POST` | Login + CSRF | Synchronous JSON chat endpoint |
| `/assistant/messages/<id>/feedback` | `POST` | Login + CSRF | Helpful / Not helpful / Report incorrect answer |
| `/library/<id>/bookmark` | `POST` | Login + CSRF | Toggle user bookmark JSON API |

---

## 3. Authentication & Database Management (Weight: 15%)

### Authentication & Access Control
- **`Flask-Login 0.6.3`:** Session authentication, `session_protection = "strong"`, custom versioned loader (`id:session_version` in `app/extensions.py`).
- **`Werkzeug 3.1.9`:** Default `scrypt` salted password hashing (`generate_password_hash` / `check_password_hash`).
- **`Flask-WTF 1.3.0` (`CSRFProtect`):** Global CSRF enforcement across HTML forms, JSON POSTs (`X-CSRFToken`), and `POST /auth/logout`.
- **Rate Limiting:** Custom thread-safe in-memory `SlidingWindowRateLimiter` (`app/services/rate_limiter.py`) on `/auth/login` (5/pair, 20/IP per 300s) and chat (20/min/user). *Limitation: single-process only.*
- **Authorisation & RBAC:** `ensure_owner()`, `active_user_required`, and `reject_tampered_user_id()` (`app/services/authorization.py`); `is_admin` flag on `User` protecting `/library/admin*` (`403` for regular users).
- **Session & Transport Hardening (`app/__init__.py`, `app/config.py`):** `HttpOnly`, `SameSite=Lax`, `Secure` + `ENABLE_HSTS` in staging/production, `Content-Security-Policy`, `Cache-Control: no-store, private` on non-static routes, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy: geolocation=(), microphone=(self), camera=()`, opt-in `ProxyFix`.

### Database Schema — 14 Verified Tables (`instance/tax_planner.db`)
| Table | Model File | Purpose |
| --- | --- | --- |
| `users` | `app/models/user.py` | Accounts, `scrypt` hash, profile context, `session_version`, `is_admin` |
| `salary_incomes` | `app/models/income.py` | 9 salary components + separate `employer_contributions` |
| `other_incomes` | `app/models/income.py` | Interest, dividends, family pension, freelance/business, agri, other |
| `house_property_incomes` | `app/models/income.py` | Property usage, ownership share, rent, municipal tax, loan interest |
| `capital_gains` | `app/models/income.py` | Asset category, dates, purchase/sale values, expenses |
| `deductions` | `app/models/deduction.py` | Claimed & server-computed eligible amounts + `claim_fingerprint` |
| `tax_calculations` | `app/models/tax.py` | Persisted Old vs New snapshots + `source_fingerprint` JSON |
| `chat_conversations` | `app/models/chat.py` | User-owned AI chat threads |
| `chat_messages` | `app/models/chat.py` | Ordered messages (`user_id NOT NULL`, `role`, `content`, `metadata_json`) |
| `chat_message_feedback` | `app/models/chat.py` | Per-user ratings (`helpful`/`not_helpful`/`incorrect_tax`) & comments |
| `tax_resources` | `app/models/library.py` | Indian Tax Library items (6 categories, FY & legal framework, verification status) |
| `resource_bookmarks` | `app/models/library.py` | Per-user Library bookmarks |
| `resource_view_history` | `app/models/library.py` | Per-user recently viewed Library items |
| `generated_reports` | `app/models/report.py` | PDF metadata referencing UUID files stored outside `static/` |

- **Migrations:** Custom additive non-destructive SQLite helper (`app/db_migrations.py`). **Alembic / Flask-Migrate: NOT IMPLEMENTED.**

---

## 4. Frontend Dashboard & AI Integration (Weight: 25%)

### Frontend Technologies
- **Markup & Templating:** HTML5 + **`Jinja2 3.1.6`** (`MarkupSafe 3.0.4` auto-escaping).
- **Styling:** Custom modular CSS3 (`design-tokens.css`, `themes.css`, `typography.css`, `base.css`, `layout.css`, `components.css`, `utilities.css`, `animations.css`, `responsive.css`, `assistant-workspace.css`). **No Bootstrap, Tailwind CSS, or React.**
- **Brand Design System:** **ArthaLedger Editorial Swiss-FinTech** (`#F7F4EE` Warm Alabaster Paper, `#141619` Obsidian, `#1D4ED8` Royal Cobalt, `#B45309` Burnished Amber) + dark theme toggle (`data-theme="dark"` persisted in `localStorage`).
- **Fonts (Google Fonts CDN):** `Fraunces` (display serif), `Plus Jakarta Sans` (UI sans), `JetBrains Mono` (`tabular-nums` INR figures).
- **Icons:** Custom inline SVG macro (`app/templates/components/_icons.html`). **No Font Awesome or Lucide.**
- **JavaScript:** Vanilla ES6+ JavaScript (`main.js`, `income.js`, `tax.js`, `simulator.js`, `analytics.js`, `assistant.js`) using the browser **Fetch API**, `ReadableStream` (for SSE), `AbortController`, `IntersectionObserver`, and `localStorage`. **No Axios.**
- **Data Visualisation:** **`Chart.js 4.4.7`** loaded via jsDelivr CDN (`overview.html`, `comparison.html`, `analytics.html`).

### AI Integration & Chatbot Evaluation
- **Provider & Model:** Local **Ollama** (`qwen2.5:1.5b`) via `urllib.request`.
- **Context & Follow-ups:** `app/services/ai/context_manager.py` keeps a bounded 8-message window, summarises older user turns into a rolling recap, and detects elliptical follow-ups (`"Give me an example"`, `"What if I invest ₹1 lakh?"`).
- **RAG Retrieval:** Pure-Python stdlib **TF/IDF-weighted lexical RAG** (`knowledge_service.py`: 17 curated entries + `library_service.py`: 23 seeded Library resources) respecting FY 2025–26 (**Income-tax Act, 1961**) vs Tax Year 2026–27 (**Income-tax Act, 2025**). **No dense embedding model or vector database (ChromaDB/FAISS) implemented.**
- **Controlled Tool Calling (`app/services/ai/tools.py`):** 9 allowlisted read-only tools wrapping Phases 3–7 (`calculate_tax`, `compare_tax_regimes`, `get_income_summary`, `get_deduction_summary`, `get_tax_saving_opportunities`, `get_tax_calculation_breakdown`, `search_tax_law_reference`, `get_tax_calendar`, `get_tax_report_summary`).
- **Streaming:** Real SSE token streaming (`POST /assistant/conversations/<id>/stream`) + **Stop Generating** + **Regenerate** (never saves incomplete replies).
- **Voice:** Browser-native **Web Speech API** (`SpeechRecognition` / `webkitSpeechRecognition` for `en-IN` input + `speechSynthesis` for read-aloud). Audio is never uploaded to the server.
- **Safety:** Prompt-injection pattern guard, `<untrusted_user_message>` delimiters, HTML/script stripping, `escapeHtml()` before safe Markdown rendering (headings, lists, tables, inline code), secret redaction.

---

## 5. Testing, Reporting & Deployment (Weight: 25%)

### Testing (Freshly Executed!)
- **Framework:** **`pytest 9.2.0`** + **Flask Test Client** + `unittest.mock.patch` (isolated `tmp_path` SQLite DB & `REPORTS_DIR` per test).
- **Browser / Coverage / Security Scanners:** Selenium, Playwright, `pytest-cov`, and offline `pip-audit` are **NOT IMPLEMENTED / NOT INSTALLED**.
- **Actual Executed Test Result (24 Dec 2026):**
  - Command: `.venv\Scripts\python.exe -m pytest -q`
  - Modules: **14 test files** (`test_foundation`, `test_auth`, `test_income`, `test_tax_engine`, `test_deductions`, `test_assistant`, `test_assistant_advanced`, `test_library_and_workspace`, `test_reports`, `test_design_system`, `test_phase9_workspace`, `test_phase10_responsive_a11y`, `test_phase11_security_perf`, `test_phase12_production`).
  - **Collected:** `126` | **Passed:** **`126`** | **Failed:** `0` | **Skipped:** `0` | **Duration:** `79.52s`.

### Reporting Technologies
- **`ReportLab 4.5.1`** (+ `pillow 13.0.0`, `charset-normalizer 3.5.3`) generates multi-page A4 PDF tax dossiers (`app/services/pdf_report_service.py`) saved outside `static/` under UUID keys in `REPORTS_DIR` (`instance/reports/`), streamed via `io.BytesIO` with owner checks and path-traversal protection. Uses ASCII `Rs.` for built-in Helvetica compatibility.
- **Excel / CSV Export:** **NOT IMPLEMENTED** (no `openpyxl`, `xlsxwriter`, or CSV download endpoints).

### Deployment & DevOps Status
- **Status:** **Local-running & `READY FOR STAGING` (NOT publicly deployed).**
- **Prepared Artifacts (Not Provisioned):** `wsgi.py`, `gunicorn.conf.py`, `Dockerfile` (non-root `python:3.14-slim`), `requirements-prod.txt` (Waitress/Gunicorn/`psycopg` template), `.github/workflows/ci.yml` (staging-gate CI, no auto prod deploy), `scripts/db_backup.py` (atomic online SQLite backup, SHA-256 checksum, verify & safe restore).
- **PostgreSQL / Cloud Hosting / Redis / SMTP / OCR:** **NOT IMPLEMENTED** (PostgreSQL URI normalization `postgres:// → postgresql+psycopg://` is prepared in `app/config.py`, but no live Postgres server or Redis rate limiter exists).

---

## 6. Complete Technology Stack Table

| Category | Technology | Version | Purpose | Actual Project File | Status |
| --- | --- | --- | --- | --- | --- |
| 1. Programming Languages | Python | `3.14.5` | Backend, tax engine, AI orchestration, scripts | `app/`, `run.py`, `wsgi.py`, `scripts/` | Implemented |
| 1. Programming Languages | HTML5 | Standard | Semantic templates & accessibility landmarks | `app/templates/**/*.html` | Implemented |
| 1. Programming Languages | CSS3 | Standard | Design tokens, themes, animations, responsive layout | `app/static/css/*.css` | Implemented |
| 1. Programming Languages | JavaScript (ES6+) | Browser native | UI interactivity, Fetch/SSE, voice, charts | `app/static/js/*.js` | Implemented |
| 1. Programming Languages | SQL (SQLite dialect) | SQLite built-in | DDL checks, PRAGMA foreign keys, integrity | `app/db_migrations.py`, `scripts/db_backup.py` | Implemented |
| 2. Backend Frameworks | Flask | `3.1.3` | Web framework, factory pattern, blueprints, SSE | `app/__init__.py`, `app/routes/*.py` | Implemented |
| 2. Backend Frameworks | Jinja2 | `3.1.6` | Server-side HTML templating & auto-escaping | `app/templates/**/*.html` | Implemented |
| 2. Backend Frameworks | Werkzeug | `3.1.9` | WSGI server (dev), `ProxyFix`, `scrypt` hashing | `app/__init__.py`, `app/models/user.py` | Implemented |
| 2. Backend Frameworks | WTForms / Flask-WTF | `3.3.2` / `1.3.0` | Server-side forms, validation & CSRF | `app/forms/*.py`, `app/extensions.py` | Implemented |
| 2. Backend Frameworks | python-dotenv | `1.2.4` | `.env` loading prior to config import | `app/__init__.py` | Implemented |
| 3. Frontend Technologies | Custom Modular CSS | — | ArthaLedger design system & animations | `app/static/css/style.css` + 9 modules | Implemented |
| 3. Frontend Technologies | Google Fonts (`Fraunces`, `Plus Jakarta Sans`, `JetBrains Mono`) | CDN | Editorial typography pairing | `app/templates/base.html` | Implemented (CDN) |
| 3. Frontend Technologies | Custom SVG Icons | — | Lightweight inline UI icons | `app/templates/components/_icons.html` | Implemented |
| 3. Frontend Technologies | Web Speech API | Browser native | Optional `en-IN` mic input & TTS read-aloud | `app/static/js/assistant.js` | Implemented |
| 3. Frontend Technologies | Bootstrap / Tailwind / React / Axios | — | Alternative UI/HTTP frameworks | — | **NOT IMPLEMENTED** |
| 4. Database Technologies | SQLite | Python built-in | Local relational DB (14 tables, FK enforced) | `instance/tax_planner.db`, `app/extensions.py` | Implemented |
| 4. Database Technologies | SQLAlchemy / Flask-SQLAlchemy | `2.1.10` / `3.1.1` | ORM, parameterized queries, `Numeric(14,2)` | `app/models/*.py` | Implemented |
| 4. Database Technologies | Custom Migration Helper | — | Non-destructive additive column/index upgrades | `app/db_migrations.py` | Implemented |
| 4. Database Technologies | PostgreSQL / Alembic / Flask-Migrate | — | Multi-user prod DB & migration tooling | `app/config.py` (URL helper only) | **NOT IMPLEMENTED** |
| 5. AI & LLM Technologies | Ollama (Local REST API) | Local daemon | Local LLM inference & NDJSON streaming | `app/services/ai/provider.py` | Implemented |
| 5. AI & LLM Technologies | `qwen2.5:1.5b` | `Q4_K_M` (986 MB) | Active local chat model via `.env` | `.env` (git-ignored) | Implemented |
| 5. AI & LLM Technologies | Python `urllib.request` | Stdlib | Zero-dependency HTTP calls to Ollama | `app/services/ai/provider.py` | Implemented |
| 5. AI & LLM Technologies | Lexical TF/IDF RAG | Stdlib | Offline rule & Library document retrieval | `knowledge_service.py`, `library_service.py` | Implemented |
| 5. AI & LLM Technologies | Read-Only Tool Registry | Custom Python | 9 safe tools wrapping Phases 3–7 | `app/services/ai/tools.py` | Implemented |
| 5. AI & LLM Technologies | Groq / OpenAI / LangChain / Embeddings / Vector DB | — | Cloud LLM or dense vector retrieval | — | **NOT IMPLEMENTED** |
| 6. API Technologies | Flask JSON + SSE (`stream_with_context`) | `3.1.3` | RESTful JSON APIs & real token streaming | `app/routes/*.py` | Implemented |
| 6. API Technologies | Fetch API + `AbortController` | Browser native | Client requests, CSRF header, stream cancel | `app/static/js/*.js` | Implemented |
| 7. Auth & Security | Flask-Login | `0.6.3` | Session auth & versioned user loader | `app/extensions.py`, `app/routes/auth.py` | Implemented |
| 7. Auth & Security | Werkzeug `scrypt` | `3.1.9` | Salted password hashing | `app/models/user.py` | Implemented |
| 7. Auth & Security | Security Headers (CSP, HSTS, `no-store`) | Custom middleware | XSS, clickjacking, caching & MIME defense | `app/__init__.py` | Implemented |
| 7. Auth & Security | `SlidingWindowRateLimiter` | Custom Python | Login & chat brute-force protection (single-proc) | `app/services/rate_limiter.py` | Implemented |
| 7. Auth & Security | Redis Rate Limiting / SMTP Reset / OCR | — | Multi-worker limiter, mail reset, OCR upload | `auth.py`, `documents/scanner.html` | **NOT IMPLEMENTED** |
| 8. Tax Calculation | Python `decimal.Decimal` | Stdlib | Exact arithmetic, Sec 288A/288B rounding | `app/services/tax_engine/*.py` | Implemented |
| 8. Tax Calculation | SHA-256 (`hashlib`) | Stdlib | Stale-snapshot & duplicate-deduction fingerprints | `tax_comparison_service.py`, `deduction_service.py` | Implemented |
| 9. Data Visualisation | Chart.js | `4.4.7` (CDN) | Doughnut, bar, comparison & trend line charts | `analytics.js`, `income.js`, `tax.js` | Implemented |
| 10. PDF & Reporting | ReportLab (+ Pillow) | `4.5.1` (`13.0.0`) | Multi-page A4 PDF dossier generation | `app/services/pdf_report_service.py` | Implemented |
| 10. PDF & Reporting | Excel / CSV Export | — | Spreadsheet export | — | **NOT IMPLEMENTED** |
| 11. Testing | pytest (+ Flask test client) | `9.2.0` | 126 automated unit, API, security & tax tests | `tests/*.py`, `pytest.ini` | Implemented |
| 11. Testing | Selenium / Playwright / Coverage / `pip-audit` | — | E2E browser, coverage & CVE scanners | `.github/workflows/ci.yml` (`pip-audit` advisory) | **NOT IMPLEMENTED** |
| 12. Development Tools | Git / GitHub / `venv` / `pip` | `2.56.0` / `26.1.1` | Version control, env isolation, deps | `.git/`, `.gitignore`, `.venv/` | Implemented |
| 13. Deployment & DevOps | `wsgi.py`, `gunicorn.conf.py`, `Dockerfile`, CI YAML, `db_backup.py` | — | Staging/prod blueprints & SQLite backup CLI | Root, `.github/workflows/ci.yml`, `scripts/` | Prepared (Not Deployed) |

---

## 7. Project Architecture Diagram

```mermaid
flowchart TD
    U["Taxpayer (Browser)"] --> FE["Frontend: HTML5 + Jinja2 + Custom CSS + Vanilla JS + Chart.js 4.4.7"]
    FE -->|HTTP / JSON / CSRF / SSE| FL["Flask 3.1.3 App Factory (9 Blueprints, Security Headers, ProxyFix)"]
    FL --> AUTH["Auth & Security: Flask-Login + scrypt + CSRF + Rate Limiter + ensure_owner()"]
    FL --> SVC["Application Services (income, deduction, optimisation, analytics, library, pdf)"]
    SVC --> TE["Deterministic Tax Engine (Python Decimal — 16 steps, FY 2025–26, DB-free)"]
    SVC --> PDF["ReportLab 4.5.1 → Private instance/reports/ (UUID PDFs)"]
    SVC --> DB[("SQLite (14 tables, SQLAlchemy 2.1.10, PRAGMA foreign_keys=ON)")]

    FE -->|Chat / SSE Stream / Web Speech API| AIB["AI Assistant Backend (chat_service.py)"]
    AIB --> CM["Context Manager (8-msg window + rolling summary + follow-up detection)"]
    AIB --> SF["Safety Guard (prompt-injection block + HTML/secret sanitiser)"]
    AIB --> TOOLS["9 Read-Only Tools (wraps Phase 3–7 services & Tax Engine)"]
    AIB --> RAG["Offline TF/IDF RAG (17 curated rules + 23 Tax Library entries)"]
    RAG --> SRC["Official .gov.in & ICAI Sources (Act 1961 vs Act 2025)"]
    AIB -->|urllib.request NDJSON stream| OLL["Local Ollama Daemon (qwen2.5:1.5b)"]
    TOOLS --> TE
    TOOLS --> DB
```

*(Planned / not yet implemented: PostgreSQL server, Redis rate limiter, dense embedding vector DB, SMTP email delivery, OCR backend, live cloud deployment.)*

---

## 8. Preliminary Evaluation Scorecard

| Evaluation Category | Weight | Est. Marks *(Preliminary)* | Evidence & Notes |
| --- | :---: | :---: | --- |
| **1. Environment Setup & Project Configuration** | 10% | **9 / 10** | Python 3.14.5 `.venv`, 4 env configs, `.env` load-order fixed, Git/GitHub pushed, `pip check` clean. *(−1: no `.env` template auto-check / local prod Waitress not installed in `.venv`.)* |
| **2. Backend & Tax Calculation Engine** | 25% | **23 / 25** | Pure DB-free `Decimal` 16-step engine, FY 2025–26 slabs, 87A + marginal relief, surcharge caps, CG 111A/112A/112/50AA, 80C–80U/HRA, stale fingerprinting. *(−2: Act 2025 calc rules & complex business/DTAA/AMT not yet modelled.)* |
| **3. Authentication & Database Management** | 15% | **13.5 / 15** | `scrypt`, `session_version`, strong CSRF, `ensure_owner`, `is_admin`, 14 normalized tables, FK enforced, `Integrity OK`. *(−1.5: single-process rate limiter, no Alembic migrations, SMTP reset disabled.)* |
| **4. Frontend Dashboard & AI Integration** | 25% | **22 / 25** | Original ArthaLedger design system + dark theme + animations + responsive A11y + ChatGPT-style workspace + real SSE streaming + Ollama `qwen2.5:1.5b` + 9 read-only tools + Indian Tax Library RAG + Web Speech. *(−3: lexical RAG not dense embeddings; 1.5B local model limits nuance; no OCR backend; CDN assets without SRI.)* |
| **5. Testing, Reporting & Deployment** | 25% | **21 / 25** | **126/126 `pytest` passing**, Chart.js 4.4.7, ReportLab PDFs, `wsgi.py`, `gunicorn.conf.py`, `Dockerfile`, CI YAML, tested backup/restore CLI. *(−4: no E2E browser/Playwright/coverage tools, no Excel/CSV export, not publicly deployed yet, offline `pip-audit` not run.)* |
| **Total** | **100%** | **88.5 / 100** | *Preliminary estimate strictly from verified code & automated tests.* |

---

## 9. Technology Explanation for Project Presentation (B.Tech Viva Notes)

1. **Python 3.14.5** — *What:* General-purpose programming language. *Why:* Strong ecosystem for web, finance, and AI. *Where:* Entire backend, tax engine, AI service, scripts, tests. *How:* Executes server logic and exact `Decimal` math. *Advantage:* Clean syntax, fast iteration, huge stdlib (`decimal`, `urllib`, `sqlite3`).
2. **Flask 3.1.3** — *What:* Lightweight Python web framework. *Why:* Flexible modular architecture without heavy boilerplate. *Where:* Application factory (`app/__init__.py`) and 9 route Blueprints. *How:* Maps HTTP/JSON/SSE URLs to Python functions and renders Jinja2 pages. *Advantage:* Easy to organize cleanly and explain in viva.
3. **SQLAlchemy 2.1.10 & SQLite** — *What:* ORM library + lightweight embedded relational database. *Why:* Safe, zero-setup storage with strict schemas and foreign keys. *Where:* `app/models/*.py` and `instance/tax_planner.db` (14 tables). *How:* Maps Python classes to SQL tables with parameterized queries. *Advantage:* Prevents SQL injection and allows switching to PostgreSQL via `DATABASE_URL`.
4. **Python `decimal.Decimal`** — *What:* Arbitrary-precision decimal arithmetic module. *Why:* Binary `float` causes rounding bugs in currency (`0.1 + 0.2 != 0.3`). *Where:* `app/services/tax_engine/*.py`. *How:* Computes slabs, rebates, surcharge, cess, and Sec 288A/288B rounding accurately. *Advantage:* Exact rupee/paisa financial accuracy.
5. **Flask-Login, Werkzeug (`scrypt`) & Flask-WTF (CSRF)** — *What:* Auth, hashing, and form-security libraries. *Why:* Financial data requires strict security and user isolation. *Where:* `app/extensions.py`, `app/models/user.py`, `app/forms/*.py`. *How:* Hashes passwords with `scrypt`, validates versioned cookies and CSRF tokens on every POST. *Advantage:* Protects against credential theft, CSRF, and cross-user IDOR attacks.
6. **Ollama + `qwen2.5:1.5b`** — *What:* Local open-weights LLM runtime and 1.5B parameter model. *Why:* Private, free, offline AI explanations with zero paid API keys. *Where:* `app/services/ai/provider.py` + `.env`. *How:* Flask calls `http://127.0.0.1:11434/api/chat` via stdlib `urllib.request` and streams tokens via SSE. *Advantage:* Taxpayer financial data never leaves the local machine.
7. **Lexical TF/IDF RAG & Read-Only Tools** — *What:* Retrieval-Augmented Generation grounded in curated sources + allowlisted backend functions. *Why:* Prevents AI hallucinations and stops the LLM from inventing tax numbers. *Where:* `knowledge_service.py`, `library_service.py`, `tools.py`. *How:* Retrieves matching FY rules/Library docs and calls the deterministic tax engine before prompting Ollama. *Advantage:* Accurate, cited, tax-year-aware explanations with zero AI arithmetic.
8. **HTML5, CSS3, Vanilla JS, Chart.js 4.4.7 & Web Speech API** — *What:* Core web UI, charting, and browser voice APIs. *Why:* Fast, dependency-light, responsive, and original interface. *Where:* `app/templates/`, `app/static/`. *How:* Renders dashboards, live charts, animations, SSE token streaming, and `en-IN` voice input/output. *Advantage:* Zero heavy JS build step and full accessibility control.
9. **ReportLab 4.5.1** — *What:* Python PDF generation library. *Why:* Taxpayers need downloadable offline reports. *Where:* `app/services/pdf_report_service.py`. *How:* Builds styled multi-page A4 reports saved under UUID filenames outside `static/`. *Advantage:* Clean, printable dossiers with owner-isolated download access.
10. **pytest 9.2.0** — *What:* Python automated testing framework. *Why:* Guarantees tax accuracy, security, and regression safety. *Where:* `tests/` (14 modules, 126 tests). *How:* Runs against isolated temporary SQLite DBs without touching real data. *Advantage:* Verified `126 passed` in `79.52s`.

---

## 10. Technical Weaknesses & Recommended Improvements

1. **Multi-Worker Rate Limiting:** Replace in-memory `SlidingWindowRateLimiter` with Redis or Nginx rate limiting before scaling beyond 1 worker.
2. **Dense Vector RAG (Optional Upgrade):** Add a configurable local embedding model + SQLite-vec/ChromaDB behind `retrieve_library_documents()` when a user opts to install one.
3. **Database Migration Tooling:** Adopt Alembic / Flask-Migrate when transitioning from SQLite to PostgreSQL for production.
4. **CDN Self-Hosting & SRI:** Self-host `chart.umd.min.js` (4.4.7) and Google Fonts (or add SRI hashes) to eliminate external network dependencies and tighten CSP.
5. **Spreadsheet Export & E2E Testing:** Add safe CSV/Excel summary export and optional Playwright browser/visual regression tests plus `pip-audit` in networked CI.
6. **External Pending Features:** Implement SMTP (for password reset/email changes) and security-hardened OCR backend (for `/documents/scanner`), plus legal review of `docs/LEGAL_AND_PRIVACY_DRAFTS.md` before public launch.
