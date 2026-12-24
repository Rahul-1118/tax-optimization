"""Development entry point for the AI-Powered Indian Tax Planning and Optimisation System.

Run locally using:
    python run.py
or via the Flask CLI:
    flask --app run:app run
"""

from __future__ import annotations

import os

from app import create_app

app = create_app()

if __name__ == "__main__":
    host = os.environ.get("FLASK_HOST", "127.0.0.1")
    port = int(os.environ.get("FLASK_PORT", "5000"))
    # Debug mode is strictly tied to the application configuration (False in production).
    app.run(host=host, port=port, debug=bool(app.config.get("DEBUG", False)))
