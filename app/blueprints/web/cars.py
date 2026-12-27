from typing import get_args

from flask import Blueprint, abort, render_template, request, url_for
from werkzeug.datastructures import MultiDict

from ...db import get_session
from ...services.cars import get_car, list_cities, search_cars
from ...validation import (
    CarSearchQuery,
    Category,
    RequestValidationError,
    parse_details_args,
    parse_search_args,
)

# Templates live in app/templates/ (the app-level folder), so no template_folder here.
web = Blueprint("web", __name__)

# The allowed values live in validation.py; the dropdown reuses them.
CATEGORIES = get_args(Category)


@web.route("/")
def index():
    args = _filled_args()
    cities = list_cities(get_session())
    if request.args.get("city"):
        try:
            query = parse_search_args(args)
        except RequestValidationError as e:
            # Show the form again with each message beside its field.
            errors = {d["field"]: d["issue"] for d in e.details}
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
    errors = None
    try:
        query = parse_details_args(car_id, _filled_args())
    except RequestValidationError as e:
        # Bad dates: still show the car, with each message beside its field.
        # (A bad car_id fails again here and gets the normal 400 page.)
        query = parse_details_args(car_id, MultiDict())
        errors = {d["field"]: d["issue"] for d in e.details}
    car = get_car(get_session(), query)
    if car is None:
        abort(404, description=f"Car {car_id} not found")
    page = render_template("detail.html", car=car, query=query, errors=errors)
    return page, 400 if errors else 200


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
