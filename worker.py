"""Cloudflare Python Workers WSGI entrypoint for ArthaLedger.

Deploy using:
    uv run pywrangler deploy
(or `npx wrangler deploy` once Python Workers tooling is installed).

Notes:
- Placed at the repository root so Wrangler's module base directory includes
  the sibling `app/` package (code, Jinja2 templates, and static assets).
- Set persistent SECRET_KEY and DATABASE_URL (PostgreSQL / Hyperdrive) using
  `npx wrangler secret put` — without DATABASE_URL, SQLite runs in ephemeral memory.
- Local Ollama (127.0.0.1:11434) is unreachable from Cloudflare's edge network;
  set AI_PROVIDER=groq + GROQ_API_KEY secret (or leave unconfigured for
  verified FY 2025-26 offline fallback explanations).
- Cloudflare exposes `vars` and secrets on `self.env` (not automatically in
  `os.environ`); the WorkerEntrypoint below syncs string bindings into
  `os.environ` before creating the Flask app on first request.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

os.environ.setdefault("CLOUDFLARE_WORKERS", "1")
os.environ.setdefault("FLASK_ENV", "production")
os.environ.setdefault("LOG_TO_FILE", "false")

_KNOWN_ENV_KEYS = (
    "SECRET_KEY",
    "FLASK_ENV",
    "DATABASE_URL",
    "CLOUDFLARE_WORKERS",
    "LOG_TO_FILE",
    "LOG_LEVEL",
    "ENABLE_HSTS",
    "TRUST_PROXY_COUNT",
    "AI_PROVIDER",
    "GROQ_API_KEY",
    "GROQ_MODEL",
    "GROQ_BASE_URL",
    "OPENAI_API_KEY",
    "OPENAI_MODEL",
    "OPENAI_BASE_URL",
    "OLLAMA_BASE_URL",
    "OLLAMA_MODEL",
    "REDIS_URL",
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_USER",
    "SMTP_PASSWORD",
    "SMTP_FROM",
    "SMTP_USE_TLS",
)

_flask_app: Any = None


def _sync_cf_env(env: Any) -> None:
    """Mirror string Cloudflare Worker vars/secrets from `self.env` into `os.environ`."""
    if env is None:
        return
    for key in _KNOWN_ENV_KEYS:
        try:
            value = getattr(env, key, None)
        except Exception:
            value = None
        if isinstance(value, str) and value:
            os.environ[key] = value


def _get_flask_app() -> Any:
    """Lazily initialise and cache the Flask app inside the worker isolate."""
    global _flask_app
    if _flask_app is None:
        from app import create_app

        env_name = os.environ.get("FLASK_ENV") or "production"
        _flask_app = create_app(config_object=env_name)
    return _flask_app


try:
    from workers import WorkerEntrypoint, wsgi  # type: ignore[import-not-found]

    class Default(WorkerEntrypoint):
        """Cloudflare Python Worker entrypoint bridging requests to Flask WSGI."""

        async def fetch(self, request: Any) -> Any:
            _sync_cf_env(getattr(self, "env", None))
            return await wsgi.fetch(_get_flask_app(), request, self.env)

except ImportError:
    # Local CPython import fallback (outside Cloudflare workerd/Pyodide runtime).
    flask_app = _get_flask_app()
    Default = flask_app
