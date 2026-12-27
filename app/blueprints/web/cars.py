from typing import get_args

from flask import Blueprint, render_template, request
from werkzeug.datastructures import MultiDict

from ...db import get_session
from ...services.cars import list_cities, search_cars
from ...validation import Category, parse_search_args

# Templates live in app/templates/ (the app-level folder), so no template_folder here.
web = Blueprint("web", __name__)

# The allowed values live in validation.py; the dropdown reuses them.
CATEGORIES = get_args(Category)


@web.route("/")
def index():
    args = MultiDict((k, v) for k, v in request.args.items(multi=True) if v)
    cities = list_cities(get_session())
    if request.args.get("city"):
        query = parse_search_args(args)
        cars, total = search_cars(query=query, session=get_session())
        return render_template(
            "search.html",
            cities=cities,
            categories=CATEGORIES,
            cars=cars,
            total=total,
            query=query,
        )
    else:
        return render_template("search.html", cities=cities, categories=CATEGORIES)
