import hmac
import re
import secrets
import sqlite3

from flask import (Blueprint, abort, flash, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from . import db

auth_bp = Blueprint("auth", __name__, template_folder="templates")
USERNAME_RE = re.compile(r"[a-z0-9_.-]{3,30}")


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


@auth_bp.before_request
def check_csrf():
    if request.method == "POST":
        sent = request.form.get("csrf_token", "").encode()
        real = session.get("csrf", "").encode()
        if not sent or not hmac.compare_digest(sent, real):
            abort(400)


def safe_next(target):
    default = url_for("dashboard")
    if not target or not target.startswith("/") or target.startswith("//") or "\\" in target:
        return default
    return target


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")
        user = db.get_user_by_name(username)
        if user and check_password_hash(user["password_hash"], password):
            session.clear()                       # session fixation ကာကွယ်
            session["user_id"] = user["id"]
            return redirect(safe_next(request.args.get("next")))
        flash("Invalid username or password.")
    return render_template("auth/login.html", title="Log in")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        pw = request.form.get("password", "")
        pw2 = request.form.get("password2", "")
        error = None
        if not USERNAME_RE.fullmatch(username):
            error = "Username must be 3-30 characters: a-z, 0-9, _ . -"
        elif len(pw) < 8:
            error = "Password must be at least 8 characters."
        elif pw != pw2:
            error = "Passwords do not match."
        if not error:
            try:
                db.create_user(username, generate_password_hash(pw), "public")
            except sqlite3.IntegrityError:
                error = "Username already taken."
        if error:
            flash(error)
        else:
            flash("Account created. Please log in.")
            return redirect(url_for("auth.login"))
    return render_template("auth/register.html", title="Register")


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("dashboard"))