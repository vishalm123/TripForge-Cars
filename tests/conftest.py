"""Shared pytest fixtures.

Tests run on their own database, never on the dev data. It is dropped and built
again from db/migrations at the start of every run, so the migrations are tested too.

Every test that uses `app`, `client` or `session` starts with exactly the rows in
SEED. Undoing each test with a rollback would not work here: create_reservation
commits for real, and the simultaneous-booking test needs several connections
that all see the same data. So the tables are emptied and refilled instead.
"""

import os
from pathlib import Path

import pytest
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url

from app import ENV_FILE, create_app

MIGRATIONS = Path(__file__).resolve().parent.parent / "db" / "migrations"

# Small enough to know by heart, so tests can check exact results.
#   CAR-1  LAX  ECONOMY  39.99  free (its only reservation is cancelled)
#   CAR-2  LAX  SUV      89.50  booked 2027-04-10 to 2027-04-15 (RS-100000)
#   CAR-3  LAX  ECONOMY  29.99  inactive
#   CAR-4  NYC  LUXURY  199.00  free
SEED = """
    TRUNCATE locations, companies, cars, reservations RESTART IDENTITY;

    INSERT INTO locations (city_code, city_name, branch_name) VALUES
        ('LAX', 'Los Angeles', 'Test Branch LAX'),
        ('NYC', 'New York', 'Test Branch NYC');

    INSERT INTO companies (company_id, name) VALUES (1, 'Test Rentals');

    INSERT INTO cars
        (car_id, company_id, city_code, category, model, seats, daily_price_usd, active)
    VALUES
        ('CAR-1', 1, 'LAX', 'ECONOMY', 'Test Mini', 5, 39.99, TRUE),
        ('CAR-2', 1, 'LAX', 'SUV', 'Test Trail', 7, 89.50, TRUE),
        ('CAR-3', 1, 'LAX', 'ECONOMY', 'Test Retired', 5, 29.99, FALSE),
        ('CAR-4', 1, 'NYC', 'LUXURY', 'Test Grand', 4, 199.00, TRUE);

    INSERT INTO reservations
        (car_id, pickup_date, return_date, driver_name, total_price_usd, status)
    VALUES
        ('CAR-2', '2027-04-10', '2027-04-15', 'Seed Driver', 447.50, 'CONFIRMED'),
        ('CAR-1', '2027-04-10', '2027-04-15', 'Seed Driver', 199.95, 'CANCELLED');
"""


@pytest.fixture(scope="session")
def database_url() -> URL:
    """An empty test database with all migrations applied."""
    url = _test_database_url()
    # A database can't be dropped while connected to it, so connect to "postgres".
    server = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with server.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" (FORCE)'))
        connection.execute(text(f'CREATE DATABASE "{url.database}"'))
    server.dispose()

    engine = create_engine(url)
    for migration in sorted(MIGRATIONS.glob("*.sql")):
        # dbmate files hold both directions; everything before "down" is "up".
        up = migration.read_text(encoding="utf-8").split("-- migrate:down")[0]
        _run_script(engine, up)
    engine.dispose()
    return url


@pytest.fixture(scope="session")
def _app(database_url):
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-only",
            "DATABASE_URL": database_url,
            "DB_STATEMENT_TIMEOUT_MS": "5000",
            "LOG_LEVEL": "INFO",
        }
    )
    yield app
    app.extensions["db_engine"].dispose()


@pytest.fixture
def app(_app):
    """The Flask app, with the database reset to SEED."""
    _run_script(_app.extensions["db_engine"], SEED)
    return _app


@pytest.fixture
def client(app):
    """Sends requests to the app without a running server."""
    return app.test_client()


@pytest.fixture
def session(app):
    """A database session, for calling services directly or checking saved rows."""
    with app.extensions["db_sessionmaker"]() as session:
        yield session


def _test_database_url() -> URL:
    """TEST_DATABASE_URL, or DATABASE_URL with "_test" added to the database name."""
    load_dotenv(ENV_FILE, override=False)
    if configured := os.environ.get("TEST_DATABASE_URL"):
        url = make_url(configured)
    elif configured := os.environ.get("DATABASE_URL"):
        url = make_url(configured)
        url = url.set(database=f"{url.database}_test")
    else:
        pytest.exit("Set DATABASE_URL or TEST_DATABASE_URL to run the tests.", 1)

    # This database gets dropped, so never accept one that might hold real data.
    if not (url.database or "").endswith("_test"):
        pytest.exit("The test database's name must end with _test.", 1)
    return url


def _run_script(engine, sql: str) -> None:
    """Run several SQL statements in one transaction (text() allows only one)."""
    with engine.begin() as connection:
        connection.connection.driver_connection.execute(sql)
