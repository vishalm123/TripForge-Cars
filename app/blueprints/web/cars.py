from flask import Blueprint, render_template

# Templates live in app/templates/ (the app-level folder), so no template_folder here.
web = Blueprint("web", __name__)


@web.route("/")
def index():
    return render_template("search.html")
