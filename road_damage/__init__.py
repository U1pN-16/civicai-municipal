from flask import Blueprint

from . import db

road_bp = Blueprint("road", __name__, template_folder="templates")
db.init_db()

from . import routes  # noqa: E402,F401
