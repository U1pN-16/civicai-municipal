from flask import abort, redirect, request, url_for

from . import db
from .decorators import get_current_user, login_required, role_required
from .routes import auth_bp, csrf_token
from .secret import get_secret_key


__all__ = ["init_auth", "login_required", "role_required",
           "get_current_user", "get_secret_key"]

# ── Access policy: project တစ်ခုလုံးရဲ့ စည်းမျဉ်းကို ဒီမှာပဲ ပြင်ပါ ──
OPEN_PATHS = {"/health"}                    # login မလိုတဲ့ path အတိအကျ
OPEN_PREFIXES = ("/auth/", "/static/")      # login မလိုတဲ့ prefix
ADMIN_PREFIXES = ("/admin", "/road/admin")  # admin သာ ဝင်လို့ရ
# ကျန်တာအားလုံး = login ဝင်ထားရမယ် (public / admin နှစ်ခုလုံး)


def _under(path, prefix):
    return path == prefix or path.startswith(prefix + "/")


def init_auth(app):
    app.config.setdefault("SESSION_COOKIE_SAMESITE", "Lax")
    db.init_db()
    app.register_blueprint(auth_bp, url_prefix="/auth")

    @app.before_request
    def enforce_access():
        path = request.path
        if path in OPEN_PATHS or path.startswith(OPEN_PREFIXES):
            return None
        user = get_current_user()
        if user is None:
            return redirect(url_for("auth.login", next=path))
        if any(_under(path, p) for p in ADMIN_PREFIXES) and user["role"] != "admin":
            abort(403)
        return None

    @app.context_processor
    def inject_auth():
        return {"current_user": get_current_user(), "csrf_token": csrf_token}