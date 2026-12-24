"""Vercel Serverless Function entry point for the Flask application."""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Ensure project root is importable inside Vercel's Python runtime.
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

# Signal serverless environment before importing the application factory.
os.environ.setdefault("VERCEL", "1")
os.environ.setdefault("FLASK_ENV", "production")

from wsgi import app  # noqa: E402, F401
