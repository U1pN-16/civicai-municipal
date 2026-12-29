import os
import secrets
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()
ROOT = Path(__file__).resolve().parent.parent


def _secret_key(app):
    """SECRET_KEY from .env, otherwise a random key saved once in instance/."""
    key = os.getenv("SECRET_KEY")
    if key:
        return key
    path = Path(app.instance_path) / "secret_key.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(secrets.token_hex(32))
    return path.read_text().strip()


def create_app():
    load_dotenv(ROOT / ".env")          # must run before modules read os.environ
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=_secret_key(app),
        SQLALCHEMY_DATABASE_URI="sqlite:///" + str(ROOT / "data" / "civic_city.db"),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        # road videos need up to ~100 MB; per-type limits are enforced in each module
        MAX_CONTENT_LENGTH=110 * 1024 * 1024,
        UPLOAD_FOLDER=str(Path(app.root_path) / "static" / "uploads"),
        YCDC_LAT=float(os.getenv("YCDC_LAT", "16.7723026")),
        YCDC_LNG=float(os.getenv("YCDC_LNG", "96.168869")),
        WASTE_BIN_MODEL_PATH=os.getenv("WASTE_BIN_MODEL_PATH", "app/models/waste_bin_best.pt"),
        WASTE_PILE_MODEL_PATH=os.getenv("WASTE_PILE_MODEL_PATH", "app/models/waste_pile_best.pt"),
        SQLALCHEMY_ENGINE_OPTIONS={"connect_args": {"timeout": 30}},
        SESSION_COOKIE_SAMESITE="Lax",
    )
    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)
    (ROOT / "data").mkdir(exist_ok=True)
    db.init_app(app)

    # CSRF for every POST + csrf_token() available in all templates
    from .security import csrf_protect, csrf_token
    app.before_request(csrf_protect)
    app.jinja_env.globals["csrf_token"] = csrf_token

    from .routes import bp
    app.register_blueprint(bp)

    # Road damage module (user's blueprint) -> /road
    from road_damage import road_bp
    app.register_blueprint(road_bp, url_prefix="/road")

    with app.app_context():
        from .models import User
        db.create_all()
        # add the bin/pile columns to a database created before this change
        from sqlalchemy import inspect, text
        columns = {c["name"] for c in inspect(db.engine).get_columns("report")}
        with db.engine.begin() as connection:
            for col in ("waste_bin_area_percent", "waste_pile_area_percent"):
                if col not in columns:
                    connection.execute(text(f"ALTER TABLE report ADD COLUMN {col} FLOAT"))
        admin_name = os.getenv("ADMIN_USERNAME", "admin")
        if not User.query.filter_by(username=admin_name).first():
            admin = User(username=admin_name, email="admin@civic.local", is_admin=True)
            admin_password = os.getenv("ADMIN_PASSWORD")
            if not admin_password:
                admin_password = secrets.token_urlsafe(24)
                print("\n[SECURITY] Initial admin account created.")
                print(f"[SECURITY] Admin username: {admin.username}")
                print(f"[SECURITY] One-time generated admin password: {admin_password}\n")
            admin.set_password(admin_password)
            db.session.add(admin)
            db.session.commit()
    return app
