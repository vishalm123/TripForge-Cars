from pathlib import Path

from dotenv import load_dotenv
from flask import Flask

from app.db import init_db
from app.errors import register_error_handlers
from app.json_provider import ContractJSONProvider
from app.request_logging import init_request_logging

from .blueprints.api.cars import api
from .blueprints.api.reservations import reservations_api
from .blueprints.health import health_bp
from .blueprints.web.cars import web

# Repo root .env, found from this file's location, not from the current folder.
# Real environment variables (Docker, CI) win over .env (override=False).
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"

REQUIRED_SETTINGS = ["SECRET_KEY", "DATABASE_URL"]


def create_app(test_config=None):
    app = Flask(__name__)
    app.json = ContractJSONProvider(app)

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
    init_request_logging(app)
    register_error_handlers(app)

    app.register_blueprint(health_bp)
    app.register_blueprint(web)
    app.register_blueprint(api, url_prefix="/api")
    app.register_blueprint(reservations_api, url_prefix="/api")

    return app
