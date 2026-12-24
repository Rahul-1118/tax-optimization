"""Gunicorn configuration for Linux staging/production deployments."""

from __future__ import annotations

import os

bind = f"0.0.0.0:{os.environ.get('PORT', '8000')}"
worker_class = "gthread"
workers = int(os.environ.get("WSGI_WORKERS", "2"))
threads = int(os.environ.get("WSGI_THREADS", "4"))
timeout = int(os.environ.get("WSGI_TIMEOUT", "60"))
graceful_timeout = 30
keepalive = 5

# Mitigate memory creep over long uptimes
max_requests = 1000
max_requests_jitter = 100

# Structured logs to stdout/stderr (no request bodies or cookies logged)
accesslog = "-"
errorlog = "-"
loglevel = os.environ.get("LOG_LEVEL", "info").lower()
access_log_format = '%(h)s %(l)s %(u)s %(t)s "%(r)s" %(s)s %(b)s %(D)sus'

preload_app = False
