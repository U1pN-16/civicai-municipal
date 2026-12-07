from functools import wraps

from flask import abort, g, redirect, request, session, url_for

from . import db


def get_current_user():
    if "auth_user" not in g:
        uid = session.get("user_id")
        g.auth_user = db.get_user(uid) if uid else None
    return g.auth_user


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if get_current_user() is None:
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def role_required(*roles):
    def deco(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user = get_current_user()
            if user is None:
                return redirect(url_for("auth.login", next=request.path))
            if user["role"] not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return deco