"""Car search and details: the SQL behind GET /api/cars and GET /api/cars/{car_id}.

No Flask here: callers pass a SQLAlchemy session and a validated query
(app/validation.py) and get plain dicts back, shaped like the `Car` schema in
docs/openapi.yaml. Money stays Decimal; converting to JSON numbers is the
route's job.

Availability rule (same as validate.sql check 9): a car is free for
[pickup, return) when it is active and NOT EXISTS a CONFIRMED reservation whose
range overlaps. The GiST index behind `reservations_no_overlap` serves it.
"""

from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from ..validation import CarDetailsQuery, CarSearchQuery

_CAR_COLUMNS = """
    c.car_id,
    co.name AS company,
    c.city_code AS city,
    l.city_name,
    c.category,
    c.model,
    c.seats,
    c.transmission,
    c.daily_price_usd,
    c.is_synthetic
"""

_FROM = """
    FROM cars c
    JOIN companies co ON co.company_id = c.company_id
    JOIN locations l ON l.city_code = c.city_code
"""

# True when no CONFIRMED reservation of car c overlaps [:pickup, :return).
_IS_FREE = """
    NOT EXISTS (
        SELECT 1
        FROM reservations r
        WHERE r.car_id = c.car_id
          AND r.status = 'CONFIRMED'
          AND daterange(r.pickup_date, r.return_date, '[)')
              && daterange(:pickup, :return, '[)')
    )
"""

# ORDER BY can't be a bound parameter, so user input only ever picks a key
# from this fixed map. car_id last: a stable order keeps pages from
# repeating or skipping rows.
_ORDER_BY = {
    "price": "c.daily_price_usd ASC, c.car_id ASC",
    "seats": "c.seats DESC, c.daily_price_usd ASC, c.car_id ASC",
}

_CENT = Decimal("0.01")


def list_cities(session: Session) -> list[dict[str, Any]]:
    """Every city in the locations table, for the search form's dropdown."""
    rows = session.execute(
        text("SELECT city_code, city_name FROM locations ORDER BY city_name")
    ).mappings()
    return [dict(row) for row in rows]


def search_cars(
    session: Session, query: CarSearchQuery
) -> tuple[list[dict[str, Any]], int]:
    """One page of active cars in a city, plus the total number of matches.

    With dates, only cars free for the whole period are returned.
    """
    conditions = ["c.active", "c.city_code = :city"]
    params: dict[str, Any] = {"city": query.city}
    if query.category is not None:
        conditions.append("c.category = :category")
        params["category"] = query.category
    if query.has_dates:
        conditions.append(_IS_FREE)
        params["pickup"] = query.pickup_date
        params["return"] = query.return_date
    where = " AND ".join(conditions)

    # A separate COUNT keeps `total` right even when offset is past the last
    # row (a window COUNT(*) OVER () would return no rows, so no total).
    total = session.execute(
        text(f"SELECT count(*) {_FROM} WHERE {where}"), params
    ).scalar_one()

    rows = session.execute(
        text(
            f"SELECT {_CAR_COLUMNS} {_FROM} WHERE {where} "
            f"ORDER BY {_ORDER_BY[query.sort]} "
            "LIMIT :limit OFFSET :offset"
        ),
        {**params, "limit": query.limit, "offset": query.offset},
    ).mappings()

    # Every returned car is free when dates were sent (the filter guarantees it).
    cars = [_to_car(row, query, available=True) for row in rows]
    return cars, total


def get_car(session: Session, query: CarDetailsQuery) -> dict[str, Any] | None:
    """One car by ID, or None. Inactive cars are still returned (they exist),
    but are never `available`."""
    params: dict[str, Any] = {"car_id": query.car_id}
    free_column = "NULL AS is_free"
    if query.has_dates:
        free_column = f"(c.active AND {_IS_FREE}) AS is_free"
        params["pickup"] = query.pickup_date
        params["return"] = query.return_date

    row = (
        session.execute(
            text(
                f"SELECT {_CAR_COLUMNS}, {free_column} {_FROM} WHERE c.car_id = :car_id"
            ),
            params,
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        return None
    return _to_car(row, query, available=row["is_free"])


def _to_car(
    row: Any, query: CarSearchQuery | CarDetailsQuery, available: bool | None
) -> dict[str, Any]:
    car = {
        "car_id": row["car_id"],
        "company": row["company"],
        "city": row["city"].strip(),  # CHAR(3) column
        "city_name": row["city_name"],
        "category": row["category"],
        "model": row["model"],
        "seats": row["seats"],
        "transmission": row["transmission"],
        "daily_price_usd": row["daily_price_usd"],
        "is_synthetic": row["is_synthetic"],
    }
    # The date fields exist only when dates were sent (see the Car schema).
    if query.days is not None:
        car["available"] = bool(available)
        car["days"] = query.days
        car["total_price_usd"] = (row["daily_price_usd"] * query.days).quantize(_CENT)
    return car
