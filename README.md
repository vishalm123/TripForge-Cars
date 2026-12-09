# RentMock: tripforge-cars

**Synthetic rental-car search and simulated reservation service** for TripForge, a collaborative AI travel planner. It will provide a REST API and server-rendered pages (Flask + Jinja) on its own PostgreSQL database.

> ⚠️ **Everything here is synthetic.** Companies, cars, prices and reservations are generated test data. Nothing is real, rentable or connected to any rental company.

---

## Status

| Area | State |
|---|---|
| Database schema, migrations, synthetic data, validation | ✅ Done (VIS-24) |
| Local dev Postgres + dbmate (`docker-compose.dev.yml`) | ✅ Done (VIS-24) |
| Flask app factory, config, SQLAlchemy, `GET /health` | ⬜ VIS-25 |
| `GET /api/cars`, `GET /api/cars/{id}` with date-aware availability, OpenAPI | ⬜ VIS-26 |
| Jinja pages: search, detail, reserve | ⬜ VIS-27 |
| `POST /api/reservations`, `GET /api/reservations/{id}` (409 on overlap) | ⬜ VIS-28 |
| pytest suite, Dockerfile (gunicorn), CI with ruff | ⬜ VIS-29 |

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
| App | Python, Flask, Jinja, SQLAlchemy, psycopg 3 |
| Database | PostgreSQL 17 + `btree_gist`, migrations with [dbmate](https://github.com/amacneil/dbmate) |
| Data generation | Python, standard library only, fixed random seed |
| Local infrastructure | Docker, Docker Compose |

## Quick start (Windows PowerShell)

**Prerequisites:** Docker Desktop, Python 3.10+ (the data generator uses only the standard library).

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

See [.env.example](.env.example).

## Changelog

See [CHANGELOG.md](CHANGELOG.md).
