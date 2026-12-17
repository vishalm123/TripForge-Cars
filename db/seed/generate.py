#!/usr/bin/env python3
"""Deterministic synthetic data generator for RentMock (tripforge-cars).

Writes a single SQL file that TRUNCATEs the tables and bulk-loads them with
COPY. Standard library only, so it runs on any Python 3.11+ and is NOT a
runtime dependency of the Flask service.

Same --seed + same sizes  ->  byte-identical output file.

Usage (from repo root):
    python db/seed/generate.py                      # dev size: 300 cars / 500 reservations
    python db/seed/generate.py --full               # target size: 3,000 / 5,000
    python db/seed/generate.py --cars 600 --reservations 900 --seed 7
"""

from __future__ import annotations

import argparse
import hashlib
import random
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

# ---------------------------------------------------------------------------
# Shared TripForge world. These values MUST match the flights/hotels generators
# (same city codes, same date window) so the agent can combine results.
# ---------------------------------------------------------------------------
WINDOW_START = date(2027, 3, 1)
WINDOW_END = date(2027, 5, 31)  # last day a car may be picked up or returned

# (city_code, city_name, branch_name)
LOCATIONS = [
    ("NYC", "New York", "New York Demo Airport Branch"),
    ("LAX", "Los Angeles", "Los Angeles Demo Airport Branch"),
    ("SFO", "San Francisco", "San Francisco Demo Airport Branch"),
    ("MIA", "Miami", "Miami Demo Airport Branch"),
    ("CHI", "Chicago", "Chicago Demo Airport Branch"),
]
DEMO_CITY = "LAX"

# Fictional rental companies (synthetic names).
COMPANIES = [
    (1, "RentMock Rentals"),
    (2, "Demo Drive"),
    (3, "Parkway Mock Cars"),
    (4, "Mileage Mates"),
    (5, "Cruise Lane Demo"),
]

# category -> (base daily price USD, seat options, fictional models, weight)
CATEGORIES = {
    "ECONOMY": (39, [4, 5], ["Mockmotors Pico", "Demo Spark", "Sampleton Mini"], 24),
    "COMPACT": (49, [5], ["Mockmotors Civet", "Demo Corolette", "Fixture Golfo"], 22),
    "MIDSIZE": (
        62,
        [5],
        ["Mockmotors Altima-ish", "Demo Camber", "Synthwood Sedan"],
        20,
    ),
    "SUV": (
        84,
        [5, 7],
        ["Mockmotors Trailmock", "Demo Explorer-ish", "Placeholder 4x4"],
        18,
    ),
    "MINIVAN": (
        96,
        [7, 8],
        ["Mockmotors Familia", "Demo Caravan-ish", "Seedman Shuttle"],
        8,
    ),
    "LUXURY": (
        165,
        [4, 5],
        ["Mockmotors Prestige", "Demo Grand Tourer", "Draftly Elite"],
        8,
    ),
}
CATEGORY_ORDER = list(CATEGORIES)  # stable order

# Price multiplier per city (cost of living / demand, invented).
CITY_FACTOR = {"NYC": 1.25, "LAX": 1.10, "SFO": 1.20, "MIA": 1.00, "CHI": 0.95}

# Rental length in days and how likely each is.
LENGTHS = [1, 2, 3, 4, 5, 6, 7, 10, 14, 21]
LENGTH_WEIGHTS = [10, 14, 18, 14, 12, 8, 12, 6, 4, 2]

FIRST_NAMES = [
    "Avery",
    "Jordan",
    "Riley",
    "Morgan",
    "Casey",
    "Taylor",
    "Quinn",
    "Rowan",
    "Sage",
    "Parker",
    "Emerson",
    "Hayden",
    "Kai",
    "Logan",
    "Reese",
    "Skyler",
]
LAST_NAMES = [
    "Testwell",
    "Sampleton",
    "Mockford",
    "Demoson",
    "Fakeley",
    "Stubbs",
    "Fixture",
    "Seedman",
    "Placeholder",
    "Synthwood",
    "Draftly",
    "Pilotson",
]

# Fixed "now" for generated timestamps -> output never depends on wall-clock time.
BOOKING_EPOCH = datetime(2026, 12, 1, tzinfo=UTC)

INACTIVE_SHARE = 0.03  # a few cars are out of service (active = false)
MIN_DEMO_CARS = 10

FULL_CARS, FULL_RESERVATIONS = 3_000, 5_000
DEV_CARS, DEV_RESERVATIONS = 300, 500


@dataclass
class Car:
    car_id: str
    company_id: int
    city_code: str
    category: str
    model: str
    seats: int
    transmission: str
    price_cents: int
    active: bool
    booked: list[tuple[date, date]] = field(
        default_factory=list
    )  # CONFIRMED [pickup, return)


@dataclass
class Reservation:
    reservation_id: str
    car_id: str
    pickup: date
    ret: date
    driver_name: str
    total_cents: int
    status: str
    created_at: datetime


def ts(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S+00:00")


def money(cents: int) -> str:
    return f"{cents // 100}.{cents % 100:02d}"


def daily_price_cents(rng: random.Random, category: str, city: str) -> int:
    base = CATEGORIES[category][0]
    dollars = max(19, round(base * CITY_FACTOR[city] * rng.uniform(0.85, 1.25)))
    return dollars * 100 - 1  # e.g. 54 -> 53.99


def generate_cars(rng: random.Random, n_cars: int) -> list[Car]:
    cities = [loc[0] for loc in LOCATIONS]
    # Every (city, category) pair gets at least one active car, so any search
    # combination has an answer. These come first and are never made inactive.
    guaranteed = [(c, cat) for c in cities for cat in CATEGORY_ORDER]
    if n_cars < len(guaranteed) + MIN_DEMO_CARS:
        raise SystemExit(f"--cars must be >= {len(guaranteed) + MIN_DEMO_CARS}")

    weights = [CATEGORIES[c][3] for c in CATEGORY_ORDER]
    cars: list[Car] = []
    for i in range(n_cars):
        if i < len(guaranteed):
            city, category = guaranteed[i]
            active = True
        else:
            city = cities[i % len(cities)]  # even split across cities
            category = rng.choices(CATEGORY_ORDER, weights=weights)[0]
            active = rng.random() >= INACTIVE_SHARE
        _, seat_options, models, _ = CATEGORIES[category]
        manual_ok = category in ("ECONOMY", "COMPACT")
        cars.append(
            Car(
                car_id=f"CAR-{1000 + i}",
                company_id=rng.choice(COMPANIES)[0],
                city_code=city,
                category=category,
                model=rng.choice(models),
                seats=rng.choice(seat_options),
                transmission="MANUAL"
                if manual_ok and rng.random() < 0.15
                else "AUTOMATIC",
                price_cents=daily_price_cents(rng, category, city),
                active=active,
            )
        )

    demo = sum(1 for c in cars if c.city_code == DEMO_CITY and c.active)
    if demo < MIN_DEMO_CARS:
        raise SystemExit(f"demo path broken: only {demo} active cars in {DEMO_CITY}")
    return cars


def overlaps(a_start: date, a_end: date, b_start: date, b_end: date) -> bool:
    """Half-open [start, end) overlap, same rule as daterange(..., '[)') && in Postgres."""
    return a_start < b_end and b_start < a_end


def generate_reservations(
    rng: random.Random, cars: list[Car], n_res: int
) -> list[Reservation]:
    active_cars = [c for c in cars if c.active]
    window_days = (WINDOW_END - WINDOW_START).days
    out: list[Reservation] = []
    number = 100000
    for _ in range(n_res):
        status = "CANCELLED" if rng.random() < 0.05 else "CONFIRMED"
        # Bounded retries keep this deterministic and fast; skip rather than double-book.
        for _attempt in range(50):
            car = rng.choice(active_cars)
            length = rng.choices(LENGTHS, weights=LENGTH_WEIGHTS)[0]
            pickup = WINDOW_START + timedelta(days=rng.randint(0, window_days - length))
            ret = pickup + timedelta(days=length)
            # CANCELLED rows may overlap anything: the exclusion constraint ignores them,
            # and the seed deliberately contains some to prove that.
            if status == "CANCELLED" or not any(
                overlaps(pickup, ret, s, e) for s, e in car.booked
            ):
                break
        else:
            continue
        if status == "CONFIRMED":
            car.booked.append((pickup, ret))
        pickup_dt = datetime(pickup.year, pickup.month, pickup.day, tzinfo=UTC)
        lead_minutes = int((pickup_dt - BOOKING_EPOCH).total_seconds() // 60)
        created = BOOKING_EPOCH + timedelta(minutes=rng.randint(0, lead_minutes - 60))
        out.append(
            Reservation(
                reservation_id=f"RS-{number}",
                car_id=car.car_id,
                pickup=pickup,
                ret=ret,
                driver_name=f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}",
                total_cents=length * car.price_cents,
                status=status,
                created_at=created,
            )
        )
        number += 1
    return out


def copy_block(table: str, columns: list[str], rows: list[list[str]]) -> str:
    # Values never contain tabs, newlines or backslashes, so no COPY escaping is needed.
    lines = [f"COPY {table} ({', '.join(columns)}) FROM stdin;"]
    lines += ["\t".join(r) for r in rows]
    lines.append("\\.")
    return "\n".join(lines) + "\n"


def render_sql(seed: int, cars: list[Car], reservations: list[Reservation]) -> str:
    out = [
        "-- GENERATED FILE. Do not edit. Re-create with: python db/seed/generate.py",
        f"-- seed={seed} cars={len(cars)} reservations={len(reservations)}",
        "\\set ON_ERROR_STOP on",
        "BEGIN;",
        "TRUNCATE reservations, cars, companies, locations RESTART IDENTITY CASCADE;",
        copy_block(
            "locations",
            ["city_code", "city_name", "branch_name"],
            [list(x) for x in LOCATIONS],
        ),
        copy_block(
            "companies", ["company_id", "name"], [[str(i), n] for i, n in COMPANIES]
        ),
        copy_block(
            "cars",
            [
                "car_id",
                "company_id",
                "city_code",
                "category",
                "model",
                "seats",
                "transmission",
                "daily_price_usd",
                "active",
            ],
            [
                [
                    c.car_id,
                    str(c.company_id),
                    c.city_code,
                    c.category,
                    c.model,
                    str(c.seats),
                    c.transmission,
                    money(c.price_cents),
                    "true" if c.active else "false",
                ]
                for c in cars
            ],
        ),
        copy_block(
            "reservations",
            [
                "reservation_id",
                "car_id",
                "pickup_date",
                "return_date",
                "driver_name",
                "total_price_usd",
                "status",
                "created_at",
            ],
            [
                [
                    r.reservation_id,
                    r.car_id,
                    r.pickup.isoformat(),
                    r.ret.isoformat(),
                    r.driver_name,
                    money(r.total_cents),
                    r.status,
                    ts(r.created_at),
                ]
                for r in reservations
            ],
        ),
        # New API reservations continue after the seeded ones.
        (
            "SELECT setval('reservation_number_seq', "
            "COALESCE((SELECT max(substring(reservation_id FROM 4)::bigint) "
            "FROM reservations), 100000), true);"
        ),
        "COMMIT;",
        "ANALYZE;",
    ]
    return "\n".join(out) + "\n"


def main() -> None:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--cars", type=int, default=DEV_CARS)
    p.add_argument("--reservations", type=int, default=DEV_RESERVATIONS)
    p.add_argument(
        "--full",
        action="store_true",
        help=f"use target sizes ({FULL_CARS}/{FULL_RESERVATIONS})",
    )
    p.add_argument("--out", type=Path, default=Path(__file__).with_name("seed.sql"))
    args = p.parse_args()
    if args.full:
        args.cars, args.reservations = FULL_CARS, FULL_RESERVATIONS

    rng = random.Random(args.seed)
    cars = generate_cars(rng, args.cars)
    reservations = generate_reservations(rng, cars, args.reservations)
    sql = render_sql(args.seed, cars, reservations)

    args.out.write_bytes(
        sql.encode("utf-8")
    )  # bytes -> identical LF output on every OS
    digest = hashlib.sha256(sql.encode("utf-8")).hexdigest()[:16]
    print(
        f"wrote {args.out} cars={len(cars)} reservations={len(reservations)} sha256[:16]={digest}"
    )


if __name__ == "__main__":
    main()
