# AI-Powered Indian Tax Planning and Optimisation System

A modular, secure, production-hardened Flask web application that helps Indian taxpayers track income, manage eligible deductions, compare the **Old vs New Tax Regimes** for **FY 2025–26 (AY 2026–27)**, consult an optional local AI Tax Assistant (Ollama), view analytics, and download PDF tax reports.

> **Current Status:** All 12 phases implemented — **READY FOR STAGING** (awaiting user approval and external items such as TLS hosting, PostgreSQL/Redis for multi-user scale, `pip-audit`, live multi-browser testing, and legal review before public production launch).

---

## Key Capabilities (Phases 1–12)

| Phase | Module | Highlights |
| --- | --- | --- |
| 1 | Foundation | Application factory (`app/__init__.py`), env configs (`development` / `testing` / `staging` / `production`), SQLite `PRAGMA foreign_keys=ON`, non-destructive migrations, error templates, logging |
| 2 | Authentication | Registration, login, logout (POST + CSRF), `scrypt` password hashing, `session_version` invalidation, sliding-window rate limiter, safe disabled forgot-password (no SMTP) |
| 3 | Income Management | Salary (9 components + separate employer contributions), Other Income, House Property, Capital Gains (`Numeric(14, 2)` Decimal), FY/AY separation (`FY 2025–26 / AY 2026–27`) |
| 4 | Tax Engine | Deterministic, DB-free Python `Decimal` engine (`FY2025-26-FA2025-v1.0`) — New (115BAC) & Old slabs, age categories, 87A rebate + marginal relief, special-rate CG (111A/112A/112/50AA), surcharge caps, 4% cess, 288A/288B rounding, stale-snapshot SHA-256 fingerprinting |
| 5 | Deductions & Optimisation | 80C/80CCC/80CCD(1)/80CCE, 80CCD(1B), 80CCD(2), 80D, 80E, 80G, 80TTA/80TTB, 80U/80DD, 24(b) ref, HRA 10(13A), duplicate `claim_fingerprint` prevention, unused-limit insights |
| 6 | AI Tax Assistant | Optional local Ollama provider (`OLLAMA_BASE_URL`, `OLLAMA_MODEL`), zero LLM tax math, curated FY 2025–26 rule retrieval, prompt-injection defense, escaped Markdown, browser Web Speech mic/TTS, offline fallback |
| 7 | Reports & Analytics | Real backend analytics APIs, Chart.js visualisations, ReportLab 4.5 A4 PDF reports stored outside `static/` under UUID keys with traversal protection & `BytesIO` streaming |
| 8 | Design System | Original FinTech SaaS identity (`#102D35` Deep Teal, `#176B5B` Emerald, `#D6A85F` Warm Gold, `#E8F2EF` Soft Mint), modular CSS tokens, dark theme toggle, dev-only `/design-system` |
| 9 | Workspace Integration | 7-group collapsible sidebar shell, Dashboard (with Tax Readiness Score), non-mutating What-If Simulator, Future Planning, Reference Centre, Tax Calendar, Settings, honest OCR-pending scanner UI |
| 10 | Responsive & A11y | 5-breakpoint `responsive.css` (`<=480` to `>=1280px`), accessible mobile nav drawer (Escape/focus restore/scroll lock), `>=44px` touch targets, `:focus-visible`, reduced-motion support |
| 11 | Testing & Security Audit | `Content-Security-Policy`, `Cache-Control: no-store, private`, `Permissions-Policy: microphone=(self)`, query-count optimisations (−35.3% opt / −42.5% analytics), [SECURITY_AND_QA_AUDIT_PHASE_11.md](SECURITY_AND_QA_AUDIT_PHASE_11.md) |
| 12 | Production Readiness | `StagingConfig`, HSTS, `ProxyFix`, `postgres://` normalization, `wsgi.py`, `gunicorn.conf.py`, `Dockerfile`, `scripts/db_backup.py`, `.github/workflows/ci.yml`, [docs/PRODUCTION_DEPLOYMENT.md](docs/PRODUCTION_DEPLOYMENT.md), [docs/LEGAL_AND_PRIVACY_DRAFTS.md](docs/LEGAL_AND_PRIVACY_DRAFTS.md) |

---

## Technology Stack

- **Runtime:** Python 3.14 (verified locally on Python 3.14.5, Windows 11)
- **Backend:** Flask 3.1, Flask-SQLAlchemy 3.1, Flask-Login 0.6, Flask-WTF 1.3, WTForms 3.3, python-dotenv
- **Database:** SQLite (dev / small single-server) or configurable PostgreSQL (`DATABASE_URL`)
- **Production WSGI:** Waitress (Windows) / Gunicorn (Linux) — see `requirements-prod.txt`
- **Reports & Visuals:** ReportLab 4.5, Chart.js, Vanilla JS, Modular CSS3 custom properties
- **AI (Optional):** Local Ollama (`OLLAMA_BASE_URL`, never auto-downloads models)
- **Testing & CI:** pytest 9.2, GitHub Actions CI (`.github/workflows/ci.yml`)

---

## Quick Start (Windows PowerShell + Python 3.14)

```powershell
# 1. Create and activate virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install verified application dependencies
pip install -r requirements.txt

# 3. Create .env and generate a strong SECRET_KEY
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"

# 4. Run development server (NEVER use in production)
python run.py
```

Open `http://127.0.0.1:5000` (health check: `http://127.0.0.1:5000/health`).

### Running Tests

Tests run against isolated temporary SQLite databases and temporary report folders — `instance/tax_planner.db` is never modified:

```powershell
pytest
```

### Production-Style Run & Database Backup

```powershell
# Atomic SQLite backup with SHA-256 verification
.\.venv\Scripts\python.exe scripts\db_backup.py backup --keep-last 14

# Verify backup integrity
.\.venv\Scripts\python.exe scripts\db_backup.py verify backups\tax_planner_YYYYMMDD_HHMMSSZ.db
```

For full Windows Waitress, Linux Gunicorn, Docker, PostgreSQL evaluation, cloud comparison, rollback, and CI/CD instructions, see **[docs/PRODUCTION_DEPLOYMENT.md](docs/PRODUCTION_DEPLOYMENT.md)**.

---

## Key Project Structure

```text
GENAI/
├── app/
│   ├── __init__.py              # Factory, security headers (CSP/HSTS/no-store), ProxyFix
│   ├── config.py                # Dev / Testing / Staging / Production configs
│   ├── db_migrations.py         # Non-destructive additive schema upgrades
│   ├── extensions.py            # SQLAlchemy, CSRF, LoginManager, SQLite FK pragma
│   ├── forms/                   # Auth, income, deduction forms
│   ├── models/                  # User, Income (4), Deduction, TaxCalculation, Chat (2), Report
│   ├── routes/                  # main, auth, income, tax, deductions, assistant, reports, workspace
│   ├── services/                # tax_engine/, tax_comparison, eligibility, optimisation, ai/, analytics, pdf
│   ├── templates/               # Jinja2 layouts, components, feature pages, errors
│   ├── static/                  # Modular CSS tokens, JS feature modules, SVG brand mark
│   └── utils/                   # FY/AY & Indian INR formatting helpers
├── docs/
│   ├── PRODUCTION_DEPLOYMENT.md # Ops, WSGI, DB, cloud, CI/CD, rollback & checklist
│   └── LEGAL_AND_PRIVACY_DRAFTS.md # Draft Privacy, Terms, AI & Tax disclaimers
├── scripts/
│   └── db_backup.py             # Atomic SQLite online backup, verify & safe restore CLI
├── .github/workflows/ci.yml     # Staging gate CI workflow (no auto prod deploy)
├── tests/                       # 12 pytest modules (isolated tmp DB & reports)
├── wsgi.py                      # Production WSGI entry point
├── gunicorn.conf.py             # Linux Gunicorn configuration
├── Dockerfile                   # Non-root Python 3.14-slim container blueprint
├── requirements.txt             # Verified core dependencies (Python 3.14)
├── requirements-prod.txt        # Optional Waitress / Gunicorn / psycopg dependencies
├── run.py                       # Local development runner only
├── .env.example                 # Placeholder-only environment template
├── TAX_RULES_FY_2025_26.md      # Verified FY 2025–26 statutory rules reference
├── DEDUCTION_RULES_FY_2025_26.md# Deduction eligibility & caps reference
├── DESIGN_SYSTEM.md             # Phase 8 UI/UX brand & token guidelines
└── SECURITY_AND_QA_AUDIT_PHASE_11.md # Phase 11 audit, benchmarks & findings
```

---

## Important Documentation

- [Production Deployment & Operations Guide](docs/PRODUCTION_DEPLOYMENT.md)
- [Draft Legal, Privacy & Tax Disclaimers](docs/LEGAL_AND_PRIVACY_DRAFTS.md)
- [Phase 11 Testing, Security & Performance Audit](SECURITY_AND_QA_AUDIT_PHASE_11.md)
- [FY 2025–26 Tax Rules Reference](TAX_RULES_FY_2025_26.md)
- [FY 2025–26 Deduction Rules Reference](DEDUCTION_RULES_FY_2025_26.md)
- [Design System Guidelines](DESIGN_SYSTEM.md)

## Contact  
- Mallam Rahul Reddy - [mrahulreddy1811@gmail.com ](mrahulreddy1811@gmail.com)
- Suragani Shalini - [shalinisuragani09@gmail.com ](shalinisuragani09@gmail.com)
- Nallakukkala Ganga - [nallakukkalaganga@gmail.com ](nallakukkalaganga@gmail.com)
- K Nithya Sri - [nithyakamepalli13@gmail.com ](nithyakamepalli13@gmail.com)
