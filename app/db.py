"""Database access: one engine (connection pool) per app, one session per request."""

from flask import Flask, current_app, g
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker


def init_db(app: Flask) -> None:
    """Create the engine for this app and register per-request session cleanup."""
    timeout_ms = app.config["DB_STATEMENT_TIMEOUT_MS"]
    engine = create_engine(
        app.config["DATABASE_URL"],
        pool_pre_ping=True,  # replace connections that died (e.g. Postgres restarted)
        pool_size=5,
        max_overflow=10,
        # libpq "options": server settings applied to every new connection.
        connect_args={
            "connect_timeout": 5,
            "options": f"-c statement_timeout={timeout_ms}",
        },
    )
    app.extensions["db_engine"] = engine
    app.extensions["db_sessionmaker"] = sessionmaker(bind=engine)
    app.teardown_appcontext(close_session)


def get_session() -> Session:
    """The current request's session, created on first use."""
    if "db_session" not in g:
        g.db_session = current_app.extensions["db_sessionmaker"]()
    return g.db_session


def close_session(exc: BaseException | None = None) -> None:
    """Runs after every request, even a failed one: hands the connection back to the pool.

    close() also rolls back anything not committed, so a crashed request
    never leaves a half-finished transaction behind.
    """
    session = g.pop("db_session", None)
    if session is not None:
        session.close()
