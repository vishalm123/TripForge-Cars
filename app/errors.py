"""App-wide error handling.

/api/... requests get the contract's JSON shape {"error": {"code", "message"}};
pages get error.html. Error details stay in the log, never in the response.
"""

from flask import Flask, current_app, jsonify, render_template, request
from sqlalchemy.exc import OperationalError
from werkzeug.exceptions import HTTPException

from .validation import RequestValidationError

# HTTP status -> contract error code (same codes as tripforge-flights).
ERROR_CODES = {
    400: "VALIDATION_ERROR",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    503: "UNAVAILABLE",
}


def register_error_handlers(app: Flask) -> None:
    # Flask picks the most specific handler: HTTP errors (404, 405, ...) go to the
    # first one, anything else that was raised (a bug) goes to the second.
    app.register_error_handler(RequestValidationError, handle_validation_error)
    app.register_error_handler(OperationalError, handle_database_unavailable)
    app.register_error_handler(HTTPException, handle_http_error)
    app.register_error_handler(Exception, handle_unexpected_error)


def handle_database_unavailable(e: OperationalError):
    # OperationalError = the database itself failed: unreachable, restarting,
    # or a query cancelled by statement_timeout. That's 503 (try again later).
    # Other SQLAlchemy errors (bad SQL, constraint bugs) are our bugs: they fall
    # through to the catch-all and give 500.
    current_app.logger.error(
        "Database unavailable on %s %s: %s",
        request.method,
        request.path,
        e.orig.__class__.__name__ if e.orig else "unknown",
    )
    return error_response(
        503, "UNAVAILABLE", "The service is temporarily unavailable. Try again later."
    )


def handle_validation_error(e: RequestValidationError):
    current_app.logger.warning(
        "%s %s -> 400 (%d invalid fields)", request.method, request.path, len(e.details)
    )
    return error_response(400, "VALIDATION_ERROR", str(e), details=e.details)


def handle_http_error(e: HTTPException):
    status = e.code or 500
    if status >= 500:
        current_app.logger.error("%s %s -> %s", request.method, request.path, status)
    else:
        # 4xx is the client's mistake, not a failure of this service.
        current_app.logger.warning("%s %s -> %s", request.method, request.path, status)
    return error_response(status, error_code(status), e.description)


def handle_unexpected_error(e: Exception):
    # Full traceback goes to the log only; the client gets a generic message.
    current_app.logger.exception(
        "Unhandled error on %s %s", request.method, request.path
    )
    return error_response(500, "INTERNAL", "Something went wrong. Please try again.")


def error_code(status: int) -> str:
    if status in ERROR_CODES:
        return ERROR_CODES[status]
    return "INTERNAL" if status >= 500 else "VALIDATION_ERROR"


def is_api_request() -> bool:
    # "/api" or "/api/...", but not e.g. "/apiary".
    return request.path == "/api" or request.path.startswith("/api/")


def error_response(
    status: int, code: str, message: str, details: list[dict[str, str]] | None = None
):
    if is_api_request():
        body = {"code": code, "message": message}
        if details:
            body["details"] = details
        return jsonify({"error": body}), status
    return render_template("error.html", status=status, message=message), status
