from typing import get_args

from flask import Blueprint, abort, redirect, render_template, request, url_for
from werkzeug.datastructures import MultiDict

from ...db import get_session
from ...services.cars import get_car, list_cities, search_cars
from ...services.reservations import (
    CarNotAvailable,
    CarNotFound,
    create_reservation,
    get_reservation,
)
from ...validation import (
    MAX_RENTAL_DAYS,
    WINDOW_END,
    WINDOW_START,
    CarSearchQuery,
    Category,
    RequestValidationError,
    parse_details_args,
    parse_reservation,
    parse_reservation_id,
    parse_search_args,
)

# Templates live in app/templates/ (the app-level folder), so no template_folder here.
web = Blueprint("web", __name__)

# The allowed values live in validation.py; the dropdown reuses them.
CATEGORIES = get_args(Category)

# The API's error wording is written for developers; visitors see these instead.
_FRIENDLY_ISSUES = {
    "is required when return_date is given": "Please choose a pickup date.",
    "is required when pickup_date is given": "Please choose a return date.",
    "must be after pickup_date": "Please choose a return date after the pickup date.",
    f"rental can be at most {MAX_RENTAL_DAYS} days": (
        f"Please choose a return date within {MAX_RENTAL_DAYS} days of pickup."
    ),
    f"must be between {WINDOW_START} and {WINDOW_END}": (
        f"Please choose a date from {WINDOW_START:%b %d} to {WINDOW_END:%b %d, %Y}."
    ),
}
# Anything else wrong with a field, such as a hand-typed ?city=XYZ.
_FRIENDLY_FIELDS = {
    "city": "Please choose a city from the list.",
    "pickup_date": "Please choose a valid pickup date.",
    "return_date": "Please choose a valid return date.",
    "category": "Please choose a category from the list.",
    "sort": "Please choose a sort order from the list.",
    "driver_name": "Please enter the driver's name (up to 100 characters).",
}


@web.route("/")
def index():
    args = _filled_args()
    cities = list_cities(get_session())
    if request.args.get("city"):
        try:
            query = parse_search_args(args)
        except RequestValidationError as e:
            # Show the form again with each message beside its field.
            errors = _form_errors(e)
            return render_template(
                "search.html", cities=cities, categories=CATEGORIES, errors=errors
            ), 400
        cars, total = search_cars(query=query, session=get_session())
        return render_template(
            "search.html",
            cities=cities,
            categories=CATEGORIES,
            cars=cars,
            total=total,
            query=query,
            paging=_paging(args, query, total),
        )
    else:
        return render_template("search.html", cities=cities, categories=CATEGORIES)


@web.get("/cars/<car_id>")
def details(car_id: str):
    return _car_page(car_id, _filled_args())


@web.post("/cars/<car_id>/reserve")
def reserve(car_id: str):
    fields = ("pickup_date", "return_date", "driver_name")
    form = MultiDict((name, request.form.get(name, "")) for name in fields)
    try:
        body = parse_reservation({**form.to_dict(), "car_id": car_id})
        reservation = create_reservation(get_session(), body)
    except RequestValidationError as e:
        return _car_page(car_id, form, errors=_form_errors(e))
    except CarNotFound as e:
        abort(404, description=str(e))
    except CarNotAvailable:
        # Someone else booked it after this visitor opened the page.
        return _car_page(car_id, form, taken=True)

    # Redirect instead of rendering here: refreshing the confirmation page
    # then repeats a harmless GET, not the booking.
    reservation_id = reservation["reservation_id"]
    return redirect(url_for("web.confirmation", reservation_id=reservation_id), 303)


@web.get("/reservations/<reservation_id>")
def confirmation(reservation_id: str):
    reservation_id = parse_reservation_id(reservation_id)
    reservation = get_reservation(get_session(), reservation_id)
    if reservation is None:
        abort(404, description=f"Reservation {reservation_id} not found")
    # The reservation only holds the car's ID; the page also shows its name.
    car_query = parse_details_args(reservation["car_id"], MultiDict())
    car = get_car(get_session(), car_query)
    return render_template("reserve.html", reservation=reservation, car=car)


def _car_page(
    car_id: str,
    form: MultiDict[str, str],
    errors: dict[str, str] | None = None,
    taken: bool = False,
):
    """The car page, for looking at a car and for a booking that didn't work.

    `form` holds what the visitor typed, so the fields keep their values.
    """
    dates = MultiDict(
        (name, form[name]) for name in ("pickup_date", "return_date") if form.get(name)
    )
    try:
        query = parse_details_args(car_id, dates)
    except RequestValidationError as e:
        # Bad dates: still show the car, with each message beside its field.
        # (A bad car_id fails again here and gets the normal 400 page.)
        query = parse_details_args(car_id, MultiDict())
        errors = {**_form_errors(e), **(errors or {})}
    car = get_car(get_session(), query)
    if car is None:
        abort(404, description=f"Car {car_id} not found")
    page = render_template(
        "detail.html", car=car, query=query, form=form, errors=errors, taken=taken
    )
    return page, 409 if taken else 400 if errors else 200


def _form_errors(error: RequestValidationError) -> dict[str, str]:
    """One friendly message per field, for showing beside it."""
    return {
        d["field"]: _FRIENDLY_ISSUES.get(d["issue"])
        or _FRIENDLY_FIELDS.get(d["field"], d["issue"])
        for d in error.details
    }


def _filled_args() -> MultiDict[str, str]:
    """The query string without blank values: HTML forms send empty fields too."""
    return MultiDict((k, v) for k, v in request.args.items(multi=True) if v)


def _paging(args: MultiDict[str, str], query: CarSearchQuery, total: int) -> dict:
    """Page numbers and links. A link is None when there is no such page."""

    def link(offset: int) -> str:
        # Same search, different offset: every other filter stays in the URL.
        return url_for("web.index", **{**args.to_dict(), "offset": offset})

    limit = query.limit
    pages = (total + limit - 1) // limit  # rounded up
    # An offset typed past the end still gets a Previous link to the last page.
    offset = min(query.offset, pages * limit)
    return {
        "page": min(offset // limit + 1, pages),
        "pages": pages,
        "prev_url": link(max(0, offset - limit)) if offset > 0 else None,
        "next_url": link(offset + limit) if offset + limit < total else None,
    }
