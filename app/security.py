"""Shared security helpers: CSRF protection and a small current-user adapter.

The road_damage blueprint (and any other module) imports login_required /
role_required / get_current_user from here, so there is exactly ONE login
system in the whole project (the CivicFlow User table).
"""
import hmac
import secrets
from functools import wraps

from flask import abort, flash, g, redirect, request, session, url_for


# ── CSRF ─────────────────────────────────────────────────
def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


def csrf_protect():
    """Run before every request. Forms send `csrf_token`, fetch() sends `X-CSRF-Token`."""
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token", "")
        real = session.get("csrf", "")
        if not sent or not real or not hmac.compare_digest(sent.encode(), real.encode()):
            abort(400, description="Invalid or missing CSRF token. Reload the page and try again.")


# ── current user (dict form, used by road_damage) ────────
def get_current_user():
    if "auth_user" not in g:
        g.auth_user = None
        uid = session.get("user_id")
        if uid:
            from . import db
            from .models import User
            u = db.session.get(User, uid)
            if u:
                g.auth_user = {"id": u.id, "username": u.username,
                               "role": "admin" if u.is_admin else "public"}
    return g.auth_user


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if get_current_user() is None:
            flash("Please sign in to continue.", "warning")
            return redirect(url_for("main.login"))
        return view(*args, **kwargs)
    return wrapped


def role_required(*roles):
    def deco(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user = get_current_user()
            if user is None:
                flash("Please sign in to continue.", "warning")
                return redirect(url_for("main.login"))
            if user["role"] not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return deco
