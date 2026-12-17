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
