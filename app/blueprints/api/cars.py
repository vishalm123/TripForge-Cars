from flask import Blueprint

api = Blueprint("api", __name__)


@api.route("/cars")
def cars():
    pagination = {"limit": 20, "offset": 0, "total": 0}
    sample_return = {"data": [], "pagination": pagination}
    return sample_return
