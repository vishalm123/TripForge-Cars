"""JSON API for reservations (contract: docs/openapi.yaml).

Thin like cars.py: validate, call the service, shape the response. The service
knows nothing about HTTP; its exceptions become 404 and 409 here.
"""

from flask import Blueprint, abort, request, url_for

from ...db import get_session
from ...services.reservations import (
    CarNotAvailable,
    CarNotFound,
    create_reservation,
    get_reservation,
)
from ...validation import parse_reservation, parse_reservation_id

reservations_api = Blueprint("reservations_api", __name__)


@reservations_api.post("/reservations")
def create():
    # silent=True: broken JSON or a wrong Content-Type gives None, which
    # validation rejects with the usual 400.
    body = parse_reservation(request.get_json(silent=True))
    try:
        reservation = create_reservation(get_session(), body)
    except CarNotFound as e:
        abort(404, description=str(e))
    except CarNotAvailable as e:
        abort(409, description=str(e))

    location = url_for(".details", reservation_id=reservation["reservation_id"])
    return reservation, 201, {"Location": location}


@reservations_api.get("/reservations/<reservation_id>")
def details(reservation_id: str):
    reservation_id = parse_reservation_id(reservation_id)
    reservation = get_reservation(get_session(), reservation_id)
    if reservation is None:
        abort(404, description=f"Reservation {reservation_id} not found")
    return reservation
