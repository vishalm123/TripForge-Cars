from pathlib import Path

from dotenv import load_dotenv
from flask import Flask
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.db import get_session, init_db

# Repo root .env, found from this file's location, not from the current folder.
# Real environment variables (Docker, CI) win over .env (override=False).
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"

REQUIRED_SETTINGS = ["SECRET_KEY", "DATABASE_URL"]


def create_app(test_config=None):
    app = Flask(__name__)
    load_dotenv(ENV_FILE, override=False)
    app.config.from_pyfile("config.py")

    # Tests pass their own values (e.g. a test DATABASE_URL); they replace env values.
    if test_config:
        app.config.update(test_config)

    missing = [key for key in REQUIRED_SETTINGS if not app.config.get(key)]
    if missing:
        raise RuntimeError(
            f"Missing required setting(s): {', '.join(missing)}. Set them in .env."
        )

    try:
        timeout_ms = int(app.config["DB_STATEMENT_TIMEOUT_MS"])
    except TypeError, ValueError:
        raise RuntimeError(
            "DB_STATEMENT_TIMEOUT_MS must be a whole number of milliseconds."
        ) from None
    if timeout_ms <= 0:
        raise RuntimeError("DB_STATEMENT_TIMEOUT_MS must be greater than 0.")
    app.config["DB_STATEMENT_TIMEOUT_MS"] = timeout_ms

    # Only after the settings are validated.
    init_db(app)

    @app.route("/hello")
    def hello():
        return "Hello, World!"

    @app.route("/health")
    def health():
        try:
            get_session().execute(text("SELECT 1"))
        except SQLAlchemyError:
            app.logger.exception("health check: database unreachable")
            error = {"code": "UNAVAILABLE", "message": "Database is unavailable."}
            return {"error": error}, 503
        return {"status": "ok"}

    return app
