from flask import Blueprint

road_bp = Blueprint("road", __name__, template_folder="templates")

from . import routes  # noqa: E402,F401