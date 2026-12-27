from flask import Blueprint, render_template, request

from ...db import get_session
from ...services.cars import list_cities, search_cars
from ...validation import parse_search_args

# Templates live in app/templates/ (the app-level folder), so no template_folder here.
web = Blueprint("web", __name__)


@web.route("/")
def index():
    cities = list_cities(get_session())
    if request.args.get("city"):
        query = parse_search_args(request.args)
        cars, total = search_cars(query=query, session=get_session())
        return render_template("search.html", cities=cities, cars=cars, total=total)
    else:
        return render_template("search.html", cities=cities)
