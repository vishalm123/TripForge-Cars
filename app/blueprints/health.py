from flask import Blueprint, current_app
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.db import get_session

health_bp = Blueprint("health", __name__)


@health_bp.route("/health")
def health():
    try:
        get_session().execute(text("SELECT 1"))
    except SQLAlchemyError:
        current_app.logger.exception("health check: database unreachable")
        error = {"code": "UNAVAILABLE", "message": "Database is unavailable."}
        return {"error": error}, 503
    return {"status": "ok"}
