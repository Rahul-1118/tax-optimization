"""Production WSGI entry point for the AI-Powered Indian Tax Planning System.

Usage examples:
  Windows (Waitress):
      waitress-serve --host=127.0.0.1 --port=8000 --threads=4 wsgi:app

  Linux (Gunicorn):
      gunicorn -c gunicorn.conf.py wsgi:app

Development server remains available via ``python run.py``.
"""

from __future__ import annotations

import os

from app import create_app

_env_name = os.environ.get("FLASK_ENV") or os.environ.get("APP_ENV") or "production"
app = create_app(config_object=_env_name)
