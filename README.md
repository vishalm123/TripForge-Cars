# RentMock: tripforge-cars

**Synthetic rental-car search and simulated reservation service** for TripForge, a collaborative AI travel planner. It provides a REST API and server-rendered pages (Flask + Jinja) on its own PostgreSQL database. You can search cars, see details and make simulated reservations, through the API or the web pages.

> ⚠️ **Everything here is synthetic.** Companies, cars, prices and reservations are generated test data. Nothing is real, rentable or connected to any rental company.

---

## Status

| Area | State |
|---|---|
| Database schema, migrations, synthetic data, validation | ✅ Done (VIS-24) |
| Local dev Postgres + dbmate (`docker-compose.dev.yml`) | ✅ Done (VIS-24) |
| Flask app factory, config, SQLAlchemy, blueprints, `GET /health`, error handling, request logging | ✅ Done (VIS-25) |
| `GET /api/cars`, `GET /api/cars/{id}` with date-aware availability, OpenAPI contract | ✅ Done (VIS-26) |
| Jinja pages: search and car details | ✅ Done (VIS-27) |
| `POST /api/reservations`, `GET /api/reservations/{id}` (409 on overlap), reserve form and confirmation page | ✅ Done (VIS-28) |
| pytest suite, Dockerfile (gunicorn), CI on GitHub Actions | ✅ Done (VIS-29) |

## Part of TripForge

| Repo | Role | Stack |
|---|---|---|
| tripforge-flights | SkyMock: flights | TypeScript, Fastify, React |
| **tripforge-cars** (this repo) | RentMock: rental cars | Python, Flask, Jinja |
| tripforge-hotels | StayMock: hotels | Go, React |
| tripforge-planner | Group chat + AI agent (Qwen via Ollama, MCP tools) | React, Python |

The planner's AI agent calls this service's **read-only search endpoints** through an MCP tool adapter. No other service reads this database directly.

## Tech stack

| Layer | Technology |
|---|---|
| App | Python 3.14, Flask, Jinja, SQLAlchemy 2, psycopg 3 |
| Packaging | [uv](https://docs.astral.sh/uv/) (`pyproject.toml` + `uv.lock`), ruff, pytest |
| Validation / API contract | Pydantic 2, OpenAPI 3.1 (`docs/openapi.yaml`, linted with Redocly) |
| Database | PostgreSQL 17 + `btree_gist`, migrations with [dbmate](https://github.com/amacneil/dbmate) |
| Data generation | Python, standard library only, fixed random seed |
| Production server | gunicorn, in a Docker image (`python:3.14-slim`) |
| Local infrastructure | Docker, Docker Compose |
| CI | GitHub Actions |

## Quick start (Windows PowerShell)

**Prerequisites:** Docker Desktop and [uv](https://docs.astral.sh/uv/). uv installs Python 3.14 (pinned in `.python-version`) and the dependencies; the data generator itself needs only Python 3.11+ and the standard library.

### 1. Configure

```powershell
Copy-Item .env.example .env
```

Edit `.env`: set `POSTGRES_PASSWORD`, and put the same password inside `DATABASE_URL`. Postgres listens on host port **5434** so it can run next to tripforge-flights (5433).

### 2. Start the database, migrate, seed and validate

```powershell
docker compose -f docker-compose.dev.yml up -d postgres
```
```powershell
docker compose -f docker-compose.dev.yml run --rm dbmate up
```
```powershell
python db/seed/generate.py
```
```powershell
docker compose -f docker-compose.dev.yml exec -T postgres psql -q -U cars_svc -d tripforge_cars -f /db/seed/seed.sql
```
```powershell
docker compose -f docker-compose.dev.yml exec -T postgres psql -U cars_svc -d tripforge_cars -f /db/seed/validate.sql
```

The last command prints `All cars data checks passed.` and a summary row, or stops with `FAIL: ...`.

### 3. Install dependencies and run the app

```powershell
uv sync
```
```powershell
uv run flask --app app run --port 3002
```

Open <http://localhost:3002/> (the search page) and <http://localhost:3002/health>. Add `--debug` for auto-reload while developing, but note that debug mode shows Flask's debugger instead of the app's 500 page.

The app refuses to start if `DATABASE_URL` or `SECRET_KEY` is missing, or if `DB_STATEMENT_TIMEOUT_MS` / `LOG_LEVEL` is invalid.

### Lint

```powershell
uv run ruff check .
```
```powershell
uv run ruff format --check .
```

Lint the API contract (from `docs/`, so `docs/redocly.yaml` is used):

```powershell
cd docs; npx --yes @redocly/cli@1.34.5 lint openapi.yaml
```

To browse it: `npx --yes @redocly/cli@1.34.5 preview-docs docs/openapi.yaml`.

### Test

The dev Postgres must be running (step 2 above).

```powershell
uv run pytest
```

- Tests never touch the dev data. They use their own database: `DATABASE_URL` with `_test` added to the name, or `TEST_DATABASE_URL` if it is set. It is **dropped and rebuilt from `db/migrations` on every run**, so the name must end in `_test`.
- Every test starts with the same four cars and two reservations (`SEED` in `tests/conftest.py`).
- Covered: search and availability edges, validation, reservations through the API and the web form, and 10 simultaneous bookings of one car.

### Run in Docker

```powershell
docker build -t rentmock:dev .
```

Inside a container, `localhost` is the container itself, so use `host.docker.internal` to reach the dev database. Put in your own password, and stop the local Flask server first (same port):

```powershell
docker run --rm -p 3002:3002 -e SECRET_KEY=dev-only -e DATABASE_URL="postgresql+psycopg://cars_svc:YOUR_PASSWORD@host.docker.internal:5434/tripforge_cars" rentmock:dev
```

The image runs gunicorn with 2 workers as a non-root user and contains no dev tools, tests or `.env`. It does not apply migrations.

### CI

`.github/workflows/ci.yml` runs on every pull request and every push to `main`:

| Job | Checks |
|---|---|
| `test` | ruff lint and format, OpenAPI lint, pytest against a temporary Postgres |
| `docker` | Builds the image, starts it and waits for `/health` to return 200 |

## HTTP endpoints

The contract is [docs/openapi.yaml](docs/openapi.yaml): it is the source of truth for parameters, rules and response shapes.

| Method | Path | Response |
|---|---|---|
| GET | `/health` | `200 {"status":"ok"}`, or `503` with error code `UNAVAILABLE` when the database is unreachable |
| GET | `/api/cars` | Search active cars in a city: `{"data": [Car], "pagination": {limit, offset, total}}` |
| GET | `/api/cars/{car_id}` | One `Car`, or `404 NOT_FOUND` |
| POST | `/api/reservations` | Reserve a car: `201` with the `Reservation` and a `Location` header, or `409 CONFLICT` when the car is not available |
| GET | `/api/reservations/{reservation_id}` | One `Reservation`, or `404 NOT_FOUND` |
| GET | `/` | HTML search page |
| GET | `/cars/{car_id}` | HTML car details page with the reserve form |
| POST | `/cars/{car_id}/reserve` | Handles the reserve form, then redirects (`303`) to the confirmation page |
| GET | `/reservations/{reservation_id}` | HTML confirmation page |

### Car search

| Query parameter | Required | Rule |
|---|---|---|
| `city` | yes | `NYC`, `LAX`, `SFO`, `MIA` or `CHI` |
| `pickup_date`, `return_date` | no | `YYYY-MM-DD`, both or neither, inside 2027-03-01 → 2027-05-31, return after pickup, 1–30 days |
| `category` | no | `ECONOMY`, `COMPACT`, `MIDSIZE`, `SUV`, `MINIVAN` or `LUXURY` |
| `sort` | no | `price` (default, cheapest first) or `seats` (most first) |
| `limit` / `offset` | no | 1–100 (default 20) / ≥ 0 (default 0) |

- **With dates**, only cars free for the whole period `[pickup_date, return_date)` are returned (no overlapping `CONFIRMED` reservation; same rule as `validate.sql`), and each car also has `available`, `days` and `total_price_usd`. Without dates, those fields are absent.
- `GET /api/cars/{car_id}` takes the same optional dates and then says whether that car is `available` (inactive cars exist but are never available).
- Money is `NUMERIC` in the database and `Decimal` in Python, sent as JSON numbers (`39.99`).
- Unknown query parameters are ignored; a repeated one (`?city=LAX&city=NYC`) is a 400.

```powershell
curl.exe "http://localhost:3002/api/cars?city=LAX&pickup_date=2027-03-15&return_date=2027-03-20&limit=2"
```
```powershell
curl.exe "http://localhost:3002/api/cars/CAR-1010?pickup_date=2027-03-15&return_date=2027-03-20"
```

### Reservations

`POST /api/reservations` takes a JSON body. All four fields are required, and unknown fields are rejected:

| Field | Rule |
|---|---|
| `car_id` | Like `CAR-1296` |
| `pickup_date`, `return_date` | Same date rules as the search |
| `driver_name` | 1–100 characters after trimming spaces, no control characters |

- The server calculates `total_price_usd` (days × daily price); clients never send a price.
- An unknown car is a `404`. A car that is already booked for any of those days, or is inactive, is a `409`.
- **Simultaneous requests:** the code does not check availability first. It locks the car's row, inserts, and lets the exclusion constraint reject an overlap (see [Data model](#data-model)). The lock makes bookings of the same car wait their turn, so the losers get a clear `409` instead of a deadlock or timeout.

```powershell
Invoke-RestMethod -Method Post -Uri http://localhost:3002/api/reservations -ContentType "application/json" -Body '{"car_id":"CAR-1296","pickup_date":"2027-04-10","return_date":"2027-04-13","driver_name":"Avery Testwell"}'
```

There is no login: anyone who knows a reservation ID can read it, and the web form has no CSRF protection. That is acceptable only because all data is synthetic.

### Web pages

| Page | What it does |
|---|---|
| `/` | Search form: city, dates, category, sort. Results show 20 cars per page with Previous / Next links that keep the filters. With dates, only free cars are listed, with the total price. |
| `/cars/{car_id}` | The car's facts and daily price. Choose dates there to see whether it is free and the total. When it is free, enter a driver name and reserve it. |
| `/reservations/{reservation_id}` | Confirmation: car, dates, driver and total. Refreshing it never books again. |

- The pages take the same query parameters and use the same validation and services as the API, so both give the same results. One difference: blank form fields (`category=`) are dropped before validation, while the API rejects them.
- Invalid input shows the form again (status 400) with a message beside the field, such as "Please choose a return date."
- If someone else books the car first, the car page comes back (status 409) with a message asking for other dates.
- One stylesheet, system fonts, no JavaScript.

**Errors** use one shape everywhere under `/api/`: `{"error": {"code", "message", "details?"}}` with codes `VALIDATION_ERROR` 400, `NOT_FOUND` 404, `METHOD_NOT_ALLOWED` 405, `CONFLICT` 409, `INTERNAL` 500, `UNAVAILABLE` 503. Validation errors list every bad field in `details` (`[{"field": "city", "issue": "..."}]`). A database that is unreachable, restarting or too slow (`statement_timeout`) gives 503 on every route. Other paths get an HTML error page. Unexpected errors return a generic message; the details go to the log only.

**Logging:** one line per request (`GET /api/cars 200 0.4ms`); 4xx are logged as warnings, crashes with the full traceback. Request bodies are never logged.

## Project structure

```text
app/
├── __init__.py          # create_app(): load .env, validate config, wire everything
├── config.py            # settings read from the environment
├── db.py                # engine (pool, statement timeout) + one session per request
├── errors.py            # JSON / HTML error responses with contract codes (400 details, 503 on DB outage)
├── json_provider.py     # Decimal -> JSON number, dates -> ISO format
├── request_logging.py   # one log line per request
├── validation.py        # query-string and reservation body rules (Pydantic), no Flask inside
├── services/
│   ├── cars.py          # search / details / city list SQL (availability with NOT EXISTS), no Flask inside
│   └── reservations.py  # create (row lock, insert, 23P01 -> CarNotAvailable) and read, no Flask inside
├── blueprints/
│   ├── health.py        # GET /health
│   ├── api/cars.py      # GET /api/cars, /api/cars/{car_id} (thin routes)
│   ├── api/reservations.py  # POST /api/reservations, GET /api/reservations/{reservation_id}
│   └── web/cars.py      # HTML pages: search, car details, reserve, confirmation; friendly error messages
├── templates/           # base.html layout, search.html, detail.html, reserve.html, error.html, macros.html (shared helpers)
└── static/style.css     # all styling
docs/
├── openapi.yaml         # API contract (source of truth)
└── redocly.yaml         # lint rules for the contract
db/
├── migrations/          # dbmate SQL migrations
└── seed/                # generate.py (synthetic data), validate.sql (invariants)
tests/
├── conftest.py          # fixtures: test database, app, client, session
└── test_*.py            # health, search, reservations
.github/workflows/ci.yml # lint, tests, Docker health check
Dockerfile               # production image (gunicorn)
```

## Data model

```mermaid
erDiagram
  locations ||--o{ cars : "city_code"
  companies ||--o{ cars : "company_id"
  cars ||--o{ reservations : "car_id"
  locations {
    char city_code PK
    text city_name
    text branch_name
  }
  companies {
    smallint company_id PK
    text name
  }
  cars {
    text car_id PK
    text category
    text model
    smallint seats
    numeric daily_price_usd
    bool active
  }
  reservations {
    text reservation_id PK
    text car_id FK
    date pickup_date
    date return_date
    text driver_name
    numeric total_price_usd
    text status
  }
```

- **One row per physical car.** A car is either free or booked for a date range; there is no "available count" column to keep in sync.
- **No double booking, enforced by the database.** The exclusion constraint `reservations_no_overlap` forbids two `CONFIRMED` reservations for the same car whose ranges `[pickup_date, return_date)` overlap. Two requests racing for the same car cannot both succeed: the loser gets SQLSTATE `23P01`, which the API turns into `409 CONFLICT`.
- **Half-open ranges.** Returning on 10 April and a new pickup on 10 April do not overlap.
- **Cancelled reservations never block a car** (the constraint has `WHERE (status = 'CONFIRMED')`).
- Rentals are 1–30 days (a `CHECK`, same limit as the API).

## Synthetic data

`db/seed/generate.py` writes `db/seed/seed.sql` (git-ignored) using `COPY`:

| Size | Cars | Reservations | Command |
|---|---:|---:|---|
| Dev (default) | 300 | 500 | `python db/seed/generate.py` |
| Full (load tests) | 3,000 | 5,000 | `python db/seed/generate.py --full` |

- **Deterministic:** the same `--seed` and sizes give a byte-identical file (the script prints a SHA-256 prefix; run it twice to check).
- 5 cities (NYC, LAX, SFO, MIA, CHI), 5 fictional companies, 6 categories. Every city has every category; about 3% of cars are inactive.
- Daily price depends on category and city, plus noise. Reservation total = days × daily price.
- Seeded `CONFIRMED` reservations never overlap (the generator tracks booked ranges per car, then the constraint re-checks them on load). A few `CANCELLED` ones overlap on purpose.
- All reservations fall inside the shared window 2027-03-01 → 2027-05-31.

`db/seed/validate.sql` checks: the exclusion constraint exists, no overlapping confirmed reservations, prices = days × daily price, reservations made before pickup and inside the window, no confirmed reservations on inactive cars, every (city, category) has a car, at least 10 LAX cars are free for 2027-03-15 → 2027-03-20 (demo path), and economy is cheaper than luxury. It runs again after the Locust concurrency experiment.

## Environment variables

Full list with comments: [.env.example](.env.example). Real environment variables (Docker, CI) take priority over `.env`.

| Variable | Required | Default | Used for |
|---|---|---|---|
| `DATABASE_URL` | yes | – | SQLAlchemy URL, e.g. `postgresql+psycopg://cars_svc:…@localhost:5434/tripforge_cars` |
| `SECRET_KEY` | yes | – | Flask session signing |
| `DB_STATEMENT_TIMEOUT_MS` | no | `5000` | Postgres cancels queries that run longer |
| `LOG_LEVEL` | no | `INFO` | `DEBUG`, `INFO`, `WARNING` or `ERROR` |
| `TEST_DATABASE_URL` | no | `DATABASE_URL` + `_test` | Tests only; this database is dropped on every run |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` / `POSTGRES_HOST_PORT` | for Docker | – / – / – / `5434` | Dev database container (`docker-compose.dev.yml`) |

## Changelog

See [CHANGELOG.md](CHANGELOG.md).
