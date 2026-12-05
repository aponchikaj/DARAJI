"""DARAJI orchestrator entry point.

Run: uv run fastapi dev src/daraji_backend/main.py --port 8000
The app is built in orchestrator/app.py; tests build their own app with create_app().
"""

from daraji_backend.orchestrator.app import create_default_app

app = create_default_app()
