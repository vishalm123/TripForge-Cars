"""Reservations: the SQL behind POST and GET /api/reservations.

No Flask here: callers pass a SQLAlchemy session and validated input
(app/validation.py) and get plain dicts back, shaped like the `Reservation`
schema in docs/openapi.yaml.

Double booking is prevented by the database, not by this code: we never ask
"is it free?" first. We insert, and the exclusion constraint
`reservations_no_overlap` rejects an overlapping CONFIRMED reservation.
"""

from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..validation import ReservationRequest

# SQLSTATE for "an exclusion constraint said no".
_EXCLUSION_VIOLATION = "23P01"

_COLUMNS = """
    reservation_id,
    car_id,
    pickup_date,
    return_date,
    return_date - pickup_date AS days,
    driver_name,
    total_price_usd,
    status,
    created_at,
    is_synthetic
"""


class CarNotFound(Exception):
    """No car with this ID."""

    def __init__(self, car_id: str):
        super().__init__(f"Car {car_id} not found")


class CarNotAvailable(Exception):
    """The car exists but can't be rented for this period."""

    def __init__(self, request: ReservationRequest):
        super().__init__(
            f"Car {request.car_id} is not available "
            f"from {request.pickup_date} to {request.return_date}"
        )


def create_reservation(session: Session, request: ReservationRequest) -> dict[str, Any]:
    """Book the car and commit. Raises CarNotFound or CarNotAvailable."""
    # The row lock makes bookings of the *same* car wait for each other, so the
    # price can't change before the insert. It also avoids deadlocks: two
    # overlapping inserts at the same moment would each wait for the other.
    car = (
        session.execute(
            text(
                "SELECT daily_price_usd, active FROM cars "
                "WHERE car_id = :car_id FOR NO KEY UPDATE"
            ),
            {"car_id": request.car_id},
        )
        .mappings()
        .one_or_none()
    )
    if car is None:
        raise CarNotFound(request.car_id)
    if not car["active"]:
        raise CarNotAvailable(request)

    try:
        row = (
            session.execute(
                text(
                    "INSERT INTO reservations "
                    "(car_id, pickup_date, return_date, driver_name, total_price_usd) "
                    "VALUES (:car_id, :pickup, :return, :driver_name, :total) "
                    f"RETURNING {_COLUMNS}"
                ),
                {
                    "car_id": request.car_id,
                    "pickup": request.pickup_date,
                    "return": request.return_date,
                    "driver_name": request.driver_name,
                    "total": car["daily_price_usd"] * request.days,
                },
            )
            .mappings()
            .one()
        )
        session.commit()
    except IntegrityError as e:
        session.rollback()
        if getattr(e.orig, "sqlstate", None) == _EXCLUSION_VIOLATION:
            raise CarNotAvailable(request) from None
        raise  # any other broken constraint is a bug, not a conflict
    return dict(row)


def get_reservation(session: Session, reservation_id: str) -> dict[str, Any] | None:
    """One reservation by ID, or None."""
    row = (
        session.execute(
            text(f"SELECT {_COLUMNS} FROM reservations WHERE reservation_id = :id"),
            {"id": reservation_id},
        )
        .mappings()
        .one_or_none()
    )
    return dict(row) if row is not None else None
