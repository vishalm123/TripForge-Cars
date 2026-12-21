"""JSON API for cars (contract: docs/openapi.yaml).

Routes stay thin: validate the query, call the service, shape the response.
Bad input (400), unknown cars (404) and database outages (503) are turned into
the contract's error shape by app/errors.py.
"""

from flask import Blueprint, abort, request

from ...db import get_session
from ...services.cars import get_car, search_cars
from ...validation import parse_details_args, parse_search_args

api = Blueprint("api", __name__)


@api.get("/cars")
def search():
    query = parse_search_args(request.args)
    results, total = search_cars(get_session(), query)
    return {
        "data": results,
        "pagination": {"limit": query.limit, "offset": query.offset, "total": total},
    }


@api.get("/cars/<car_id>")
def details(car_id: str):
    query = parse_details_args(car_id, request.args)
    car = get_car(get_session(), query)
    if car is None:
        abort(404, description=f"Car {car_id} not found")
    return car
