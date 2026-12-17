"""One log line per request: method, path, status, duration in ms.

Never logs request bodies (driver names are personal data, even if synthetic).
"""

import time

from flask import Flask, current_app, g, request


def init_request_logging(app: Flask) -> None:
    level = str(app.config["LOG_LEVEL"]).upper()
    try:
        app.logger.setLevel(level)
    except ValueError:
        raise RuntimeError(
            f"LOG_LEVEL={level!r} is not valid (use DEBUG, INFO, WARNING or ERROR)."
        ) from None

    app.before_request(_start_timer)
    # Also runs for responses made by the error handlers, so errors are logged too.
    app.after_request(_log_request)


def _start_timer() -> None:
    g.request_started = time.perf_counter()


def _log_request(response):
    started = g.get("request_started")
    duration_ms = (time.perf_counter() - started) * 1000 if started else 0.0
    current_app.logger.info(
        "%s %s %s %.1fms",
        request.method,
        request.path,
        response.status_code,
        duration_ms,
    )
    return response
