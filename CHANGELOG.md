# Changelog

Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- Repository skeleton: README, CLAUDE.md, `.env.example`, `.gitignore`, `.gitattributes` (VIS-24).
- Migration `20261207000001_create_cars_schema`: locations, companies, cars, reservations. Double booking is blocked in the database by the exclusion constraint `reservations_no_overlap` (btree_gist, half-open date ranges, CONFIRMED rows only); rentals are limited to 1–30 days (VIS-24).
- Deterministic synthetic data generator (`db/seed/generate.py`, 300 cars / 500 reservations in dev, 3,000 / 5,000 with `--full`) and invariant checks (`db/seed/validate.sql`) (VIS-24).
- uv project (`pyproject.toml`, `uv.lock`, `.python-version` = 3.14) with Flask, SQLAlchemy, psycopg 3, python-dotenv; pytest and ruff as dev dependencies (PR #2, VIS-25).
- Flask application factory `create_app(test_config=None)`: loads the repo's `.env` (real environment variables win), lets tests override settings, and refuses to start when `DATABASE_URL` or `SECRET_KEY` is missing or `DB_STATEMENT_TIMEOUT_MS` / `LOG_LEVEL` is invalid (VIS-25).
- `app/db.py`: one SQLAlchemy engine per app (pool with `pool_pre_ping`, 5 s connect timeout, Postgres `statement_timeout` from `DB_STATEMENT_TIMEOUT_MS`) and one session per request, always closed in `teardown_appcontext`. Verified no leaked connections after failed requests (VIS-25).
- Blueprints: `health` (`GET /health`, 200 or 503 `UNAVAILABLE`), `api` under `/api` (placeholder `GET /api/cars`) and `web` (placeholder search page). Jinja layout `base.html` with `search.html` and `error.html` (VIS-25).
- App-wide error handling: `/api/*` errors use `{"error":{code,message}}` with contract codes (`VALIDATION_ERROR`, `NOT_FOUND`, `METHOD_NOT_ALLOWED`, `CONFLICT`, `INTERNAL`, `UNAVAILABLE`); other paths get an HTML error page; unexpected errors return a generic message and are logged with a traceback (VIS-25).
- Request logging: one line per request (method, path, status, duration in ms) at `LOG_LEVEL`; 4xx logged as warnings; request bodies are never logged (VIS-25).
- OpenAPI 3.1 contract `docs/openapi.yaml` for `/health`, `GET /api/cars` and `GET /api/cars/{car_id}`, linted with Redocly (`docs/redocly.yaml`) (VIS-26).
- Query validation with Pydantic (`app/validation.py`): city/category/sort enums, limit/offset bounds, `car_id` pattern, strict `YYYY-MM-DD` dates, both-or-neither dates inside 2027-03-01 → 2027-05-31, 1–30 days; repeated parameters rejected. Errors return 400 `VALIDATION_ERROR` with `details: [{field, issue}]` (VIS-26).
- `GET /api/cars`: active cars in a city, optional category, sorted by price or seats with a stable tie-breaker, paginated with an exact `total`. With dates, only cars with no overlapping `CONFIRMED` reservation (`NOT EXISTS` + `daterange &&`), plus `available`, `days` and `total_price_usd` (VIS-26).
- `GET /api/cars/{car_id}`: one car, 404 if unknown; with dates, whether it is available and the total price (VIS-26).
- Database outages (`OperationalError`: unreachable, restarting, `statement_timeout`) return 503 `UNAVAILABLE` on every route (VIS-26).
- Search page `/`: city list from the `locations` table, dates, category and sort; results table with the total price when dates are given; Previous / Next paging that keeps the filters (VIS-27).
- Car details page `/cars/{car_id}`, linked from the results, with a date form that shows availability and the total price; unknown cars get the 404 page (VIS-27).
- Friendly validation messages beside each form field on both pages (status 400); the API's error wording is unchanged (VIS-27).
- Responsive styling for all pages, including the error page (`app/static/style.css`): one stylesheet, system fonts, no JavaScript (VIS-27).
- `POST /api/reservations`: reserves a car and returns 201 with a `Location` header; the server calculates the total. 404 for an unknown car, 409 `CONFLICT` when the car is inactive or already booked, 400 for an invalid body, including unknown fields (VIS-28).
- `GET /api/reservations/{reservation_id}`: one reservation, 404 if unknown (VIS-28).
- Safe simultaneous bookings: no availability check before the insert; the exclusion constraint rejects overlaps (SQLSTATE `23P01` becomes 409), and a row lock on the car avoids deadlocks. Checked by hand with 10 simultaneous requests for one car: exactly one succeeds (VIS-28).
- Reserve form on the car page and confirmation page `/reservations/{reservation_id}`. The form redirects after saving, so a refresh does not book again (VIS-28).
- pytest suite (47 cases) on a separate database that is rebuilt from the migrations on every run: health, search and availability edges, validation, reservations (API and web form), simultaneous bookings and the row lock (VIS-29).
- `Dockerfile` (`python:3.14-slim`, gunicorn with 2 workers on port 3002, non-root user, no dev dependencies) and `.dockerignore` (VIS-29).
- GitHub Actions CI: ruff, OpenAPI lint and pytest with a Postgres service; a second job builds the image, starts it and checks `/health` (VIS-29).

### Changed
- Money (`Decimal`) is serialized as a JSON number instead of a string, app-wide (`app/json_provider.py`) (VIS-26).
- Error responses may include `details` (VIS-26).
- Dates in JSON are `YYYY-MM-DD` and timestamps are UTC ISO 8601 (`2026-12-27T21:30:00.000Z`) instead of Flask's default HTTP date format, app-wide (`app/json_provider.py`) (VIS-28).

### Fixed
- Migration `20261207000001`: restored the `NUMERIC` type, split by accident in a later commit. Databases created before that were not affected; new ones failed to migrate (VIS-29).
