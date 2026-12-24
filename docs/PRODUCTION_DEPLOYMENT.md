# Production Deployment & Operations Guide (Phase 12)

**Application:** AI-Powered Indian Tax Planning and Optimisation System  
**Target Runtime:** Python 3.14.x (verified locally on Python 3.14.5, Windows 11)  
**Rules Scope:** FY 2025–26 / AY 2026–27 (`FY2025-26-FA2025-v1.0`)

> **Important:** Nothing in this guide automatically provisions cloud servers, purchases paid plans, downloads AI models, or deploys to production. Always run through **Staging** first, verify backups, and obtain explicit approval before real user data migration or public release.

---

## 1. Environment Configuration Matrix

| Environment | `FLASK_ENV` | `DEBUG` | Secure Cookies | HSTS | `SECRET_KEY` Policy | Default DB |
| --- | --- | --- | --- | --- | --- | --- |
| Development | `development` | `True` | `False` (HTTP localhost) | `False` | Ephemeral fallback if unset | `instance/tax_planner.db` |
| Testing | `testing` | `False` | `False` | `False` | Fixed test-only key | Isolated `tmp_path` SQLite |
| Staging | `staging` | `False` | `True` (HTTPS required) | `True` (default) | **Mandatory** (rejects placeholders) | Env `DATABASE_URL` |
| Production | `production` | `False` | `True` (HTTPS required) | `True` (default) | **Mandatory** (rejects placeholders) | Env `DATABASE_URL` |

---

## 2. Environment Variable Reference

Copy `.env.example` to `.env` locally (never commit `.env`). In cloud hosting, configure these via the platform's encrypted secret manager.

| Variable | Required in Prod | Default | Purpose |
| --- | --- | --- | --- |
| `FLASK_ENV` | Yes | `development` | `development` / `testing` / `staging` / `production` |
| `SECRET_KEY` | **Yes** | None in staging/prod | 64+ hex random key (`python -c "import secrets; print(secrets.token_hex(32))"`) |
| `DATABASE_URL` | Recommended | `sqlite:///instance/tax_planner.db` | SQLAlchemy URI; `postgres://` is auto-normalized to `postgresql+psycopg://` |
| `REPORTS_DIR` | Recommended | `instance/reports` | Private non-public directory for PDF reports (MUST remain outside `app/static/`) |
| `WSGI_WORKERS` / `WSGI_THREADS` / `WSGI_TIMEOUT` | Optional | `2` / `4` / `60` | Gunicorn worker/thread/timeout tuning (`gunicorn.conf.py`) |
| `PORT` | Optional | `8000` | Production server bind port |
| `ENABLE_HSTS` | Optional | `true` in staging/prod | Adds `Strict-Transport-Security` header (HTTPS deployments only) |
| `TRUST_PROXY_COUNT` | Behind reverse proxy | `0` | Set to `1` behind trusted Nginx/Caddy/cloud load balancer (`ProxyFix`) |
| `PREFERRED_URL_SCHEME` | Optional | `https` in staging/prod | Scheme used when generating external URLs |
| `SESSION_LIFETIME_MINUTES` | Optional | `60` | Permanent session lifetime |
| `LOG_LEVEL` / `LOG_TO_FILE` | Optional | `INFO` / `true` | Rotating file log inside `instance/app.log` (1 MiB × 3 backups) |
| `LOGIN_RATE_LIMIT_*` | Optional | `5` / `20` / `300s` | Sliding-window login brute-force protection |
| `PASSWORD_RESET_EMAIL_ENABLED` | Optional | `false` | Keep `false` until verified SMTP provider + signed token flow exist |
| `OLLAMA_BASE_URL` / `OLLAMA_MODEL` / `OLLAMA_TIMEOUT_SECONDS` | Optional | `http://127.0.0.1:11434` / `llama3.2` / `60` | Local/private Ollama endpoint (never expose publicly) |
| `CHAT_RATE_LIMIT_*` / `CHAT_MAX_MESSAGE_LENGTH` | Optional | `20` / `60s` / `2000` | AI assistant rate & message-size bounds |

---

## 3. Production Startup Commands

**Never run `python run.py` or `flask run` in production.**

### A. Windows — Local Production-Style Test (Waitress)
```powershell
.\.venv\Scripts\Activate.ps1
# Install waitress once in your target environment after verifying Python 3.14 wheel support:
pip install -r requirements-prod.txt

$env:FLASK_ENV = "production"
$env:SECRET_KEY = python -c "import secrets; print(secrets.token_hex(32))"
$env:ENABLE_HSTS = "false"  # local HTTP test only; keep true behind HTTPS!
waitress-serve --host=127.0.0.1 --port=8000 --threads=4 wsgi:app
```

### B. Linux — Production / Staging Server (Gunicorn)
```bash
export FLASK_ENV=production
export SECRET_KEY="<64-char-random-hex>"
export TRUST_PROXY_COUNT=1
gunicorn -c gunicorn.conf.py wsgi:app
```

### C. Development (Unchanged)
```powershell
.\.venv\Scripts\Activate.ps1
python run.py
```

---

## 4. Database Production Strategy (SQLite vs PostgreSQL)

### Current Status (SQLite)
- Suitable for local development, demos, and single-server small-scale deployments (<= low concurrent writes).
- `PRAGMA foreign_keys=ON` is enforced on every SQLAlchemy SQLite connection (`app/extensions.py`).
- All monetary fields use `Numeric(14, 2, asdecimal=True)` (Python `Decimal`).
- Non-destructive additive migrations live in `app/db_migrations.py` (`ensure_users_schema`).

### PostgreSQL Recommendation for Multi-User Production
SQLite serializes concurrent writes and does not persist cleanly on ephemeral cloud containers. **PostgreSQL is recommended before multi-user public launch.**

- **Already prepared:** `DATABASE_URL` supports `postgresql+psycopg://...` and auto-normalizes legacy `postgres://...` URIs.
- **SQLite-specific code to watch when switching to PostgreSQL:**
  1. `app/extensions.py` (`_set_sqlite_pragma`): already guarded with `isinstance(dbapi_connection, sqlite3.Connection)` — safely no-ops on PostgreSQL.
  2. `app/db_migrations.py`: uses standard `ALTER TABLE ... ADD COLUMN` and `CREATE INDEX IF NOT EXISTS`, both valid in PostgreSQL 9.6+.
  3. **Backup scripts:** `scripts/db_backup.py` is SQLite-only; switch to `pg_dump` / `pg_restore` (or managed automated PostgreSQL snapshots) when using PostgreSQL.
- **Safe Migration Procedure (NEVER auto-run on live data):**
  1. Verify a fresh backup via `scripts/db_backup.py backup`.
  2. Provision an empty PostgreSQL database in staging (requires user approval).
  3. Uncomment `psycopg[binary]` in `requirements-prod.txt` and verify Python 3.14 wheel availability.
  4. Initialize schema safely using `create_app("staging")` (runs `db.create_all()` + `ensure_users_schema`).
  5. If real data exists, run a one-time export/import script under maintenance mode, compare per-table row counts and checksums, and verify login + tax recalculations before switching traffic.

### SQLite Backup, Verification & Restore (`scripts/db_backup.py`)
```powershell
# Create an atomic online backup with SHA-256 checksum & optional retention
.venv\Scripts\python.exe scripts\db_backup.py backup --keep-last 14

# Verify integrity of any DB or backup file (read-only)
.venv\Scripts\python.exe scripts\db_backup.py verify backups\tax_planner_YYYYMMDD_HHMMSSZ.db

# Restore safely to a NEW target path (refuses overwrite without --force)
.venv\Scripts\python.exe scripts\db_backup.py restore backups\tax_planner_YYYYMMDD_HHMMSSZ.db --target instance\tax_planner_restored.db
```
**Recommended Schedule:** Daily automated encrypted backup + pre-release manual backup + monthly restore drill to an isolated path.

---

## 5. Private File Storage & Document Security

- Generated PDF reports are written outside `app/static/` into `REPORTS_DIR` (default `instance/reports/`) using random UUID storage keys.
- `resolve_safe_report_path()` prevents directory traversal (`../`).
- Downloads stream through `io.BytesIO` after verifying authentication and `ensure_owner()`.
- **OCR / Document Uploads:** Currently **disabled** at `/documents/scanner` until a real OCR backend is implemented and security-tested (MIME magic-byte validation, antivirus scanning, size caps, retention deletion, and encrypted private storage).
- **Object Storage Evaluation:** For stateless multi-instance cloud hosting, evaluate S3-compatible private buckets (pre-signed short-lived download URLs, server-side encryption, never public-read) — do **not** provision paid object storage without user approval.

---

## 6. AI & Ollama Production Configuration

- Keep Ollama bound to `127.0.0.1:11434` (or a private VPC/internal container network). **Never expose port `11434` to the public internet.**
- Never auto-download models or call paid third-party AI APIs without explicit user consent and privacy disclosures.
- **Cloud Hosting Limitation:** Typical free/low-cost PaaS web dynos cannot run local Ollama models (no GPU, limited RAM). On cloud hosts without a private Ollama service:
  - The core tax calculator, deductions, income tracking, analytics, and PDF reports continue working normally.
  - `/assistant/` detects Ollama unavailability cleanly and shows verified FY 2025–26 rule-based fallback guidance.
  - Never send private taxpayer records to an external LLM API without explicit opt-in consent.

---

## 7. Deployment Options Comparison (Verify Python 3.14 Support Before Choosing)

> **Verification Note:** Cloud provider runtime images evolve frequently. **Confirm Python 3.14 support directly in the provider's documentation or build logs before provisioning** (none of these providers were provisioned or tested from this offline sandbox).

| Option | Python 3.14 / WSGI | DB & Persistent Files | Ollama Compatibility | Cost / Free-Tier Caveats | Complexity |
| --- | --- | --- | --- | --- | --- |
| **1. Local Production-Style (Windows Waitress / Linux Gunicorn)** | **Verified locally** (Python 3.14.5) | Local SQLite + `instance/reports/` (manual backups) | **Full** (runs alongside local `ollama.exe`) | Free (uses local hardware); no public TLS unless tunneled | Low |
| **2. Self-Managed Linux VPS (e.g., Ubuntu + Gunicorn + Nginx/Caddy + PostgreSQL)** | **High** (Docker `python:3.14-slim` or custom build; verify image tag) | PostgreSQL + persistent disk volume | Possible on CPU/GPU VPS (high RAM needed for LLM) | Low monthly cost (paid); full control over TLS, backups, firewall | Medium–High |
| **3. Container/PaaS Hosting (e.g., Render / Railway / Fly.io)** | Verify `PYTHON_VERSION=3.14` or deploy via `Dockerfile` | Managed PostgreSQL + persistent volume/object storage | Typically **unavailable** on free/starter tiers | Free tiers sleep, have ephemeral disks (data loss for SQLite/PDFs without volumes), and bandwidth limits | Low–Medium |

**Recommended Staging Path:** Test locally with Waitress (`wsgi:app`), then deploy via Docker + managed PostgreSQL to a staging environment behind HTTPS with automated backups before considering any paid production launch.

---

## 8. CI/CD & Staging-First Release Workflow

- Workflow file: `.github/workflows/ci.yml`
- Triggers on push/PR to `main` / `develop`:
  1. Installs Python 3.14 and `requirements.txt`.
  2. Runs `pip check`.
  3. Runs full `pytest` suite (blocks merge/release on failure).
  4. Validates `staging` and `production` config security guards.
  5. Runs isolated SQLite backup & restore smoke test.
  6. Runs informational `pip-audit` CVE check (networked CI).
- **No automatic production deployment.** Promote releases manually: `PR -> CI Pass -> Staging Deploy -> Smoke Tests -> Manual Approval -> Production Deploy`.

---

## 9. Monitoring, Maintenance & Incident Response

- **Health Check:** `GET /health` returns HTTP `200` (`status: ok`, `database: ok`, `environment`, `rules_version`, `ollama_configured`) or HTTP `503` if DB fails. Point uptime monitors at `/health`.
- **Log Inspection:** Logs go to stdout/stderr (Gunicorn) and optionally `instance/app.log` (rotating 1 MiB × 3). Verify no passwords, CSRF tokens, or complete financial records are logged.
- **Maintenance Cadence:**
  - Weekly: review uptime/5xx logs and disk usage for `instance/reports/` and `backups/`.
  - Monthly: run dependency updates (`pip list --outdated`), `pip-audit`, and a backup restore drill to a temp path.
  - Annually (Union Budget / Finance Act): add a new FY rule module in `app/services/tax_engine/tax_rules.py` and verify every slab/rebate/surcharge rule against official government notifications **without** overwriting previous FY snapshots.
- **Incident Response:** Rotate `SECRET_KEY` immediately (invalidates sessions/CSRF), preserve logs without exposing user data, isolate affected service, assess impact, notify affected users if required under applicable law, patch, verify via `pytest`, and document post-mortem.

---

## 10. Rollback & Troubleshooting Procedure

### Application Rollback
1. Revert to the previous known-good Git commit / container tag.
2. Confirm `requirements.txt` matches the rolled-back tag.
3. Restart WSGI service (`systemctl restart tax-planner` or platform rollback button).
4. Probe `GET /health` (expect HTTP `200`) and run login + tax calculation smoke test.
5. **Database note:** Because `app/db_migrations.py` only adds nullable/defaulted columns and indexes, older code usually runs safely against the newer schema. Only restore a database backup if data corruption occurred — and always back up the current state first before replacing any DB!

### Common Troubleshooting
- `RuntimeError: SECRET_KEY environment variable must be set...` → set a strong random `SECRET_KEY` in env (not the `.env.example` placeholder).
- Login redirects loop / cookies not saved on local HTTP → use `FLASK_ENV=development`, or set `ENABLE_HSTS=false` and avoid `SESSION_COOKIE_SECURE=true` without HTTPS.
- AI Assistant says service unavailable → check `OLLAMA_BASE_URL` and confirm Ollama is running (`Invoke-RestMethod http://127.0.0.1:11434/api/tags`). Core tax modules work without Ollama.
- PDF shows `Rs.` instead of `₹` → intentional for universal built-in ReportLab Helvetica font compatibility.
- Multi-worker rate limit inconsistency → replace in-memory `SlidingWindowRateLimiter` with Redis or reverse-proxy (`limit_req`) rules.

---

## 11. Final Pre-Release Checklist

- [x] All 12 development phases reviewed.
- [x] Phase 11 critical tests passed (`110+` tests passing, 0 failed).
- [x] No unresolved critical or high findings from local code/test audit.
- [x] FY 2025–26 tax calculation accuracy verified against hand-computed official rules.
- [x] User data isolation (`ensure_owner`, `reject_tampered_user_id`) verified.
- [x] Authentication, `scrypt` hashing, CSRF, and session versioning verified.
- [x] Production/staging secret validation & `.gitignore` exclusions implemented.
- [x] Debug mode disabled and blocked in production config.
- [x] SQLite atomic backup & integrity-verified restore tested in isolated temp dir.
- [x] Private file storage (`REPORTS_DIR` / `instance/reports/`) outside `static/` verified.
- [x] HTTPS, HSTS, Secure cookies, CSP, and `ProxyFix` documented and implemented.
- [x] AI/Ollama graceful offline fallback verified.
- [x] `/health` readiness check available.
- [x] Structured logging & safe error pages reviewed.
- [x] Staging deployment & rollback instructions prepared.
- [x] Privacy, Terms, AI, and Tax disclaimer drafts prepared (`docs/LEGAL_AND_PRIVACY_DRAFTS.md`).
- [x] Final documentation completed.
- [ ] **External/Manual:** Provision real TLS certificate + hosting + managed PostgreSQL (multi-user prod).
- [ ] **External/Manual:** Replace in-memory rate limiter with Redis / reverse-proxy rate limiting for multi-worker deployments.
- [ ] **External/Manual:** Run `pip-audit` in a networked environment and review any advisories.
- [ ] **External/Manual:** Complete live multi-browser, mobile hardware, Lighthouse/`axe-core`, and screen-reader testing.
- [ ] **External/Manual:** Configure SMTP (if enabling password reset / email changes) and implement/security-test OCR backend (if enabling document uploads).
- [ ] **External/Manual:** Qualified legal review of privacy policy, terms, and India DPDP Act 2023 obligations before public launch.
