"""Authentication and role-based access control for SyllabusSync."""

from functools import wraps
import os
from pathlib import Path
from flask import Blueprint, abort, flash, g, redirect, render_template, request, session, url_for
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.security import check_password_hash

from database.db import get_db

auth_bp = Blueprint("auth", __name__)


def get_current_user():
    """Return the currently signed-in SyllabusSync user from SQLite, or None."""
    if hasattr(g, "current_user"):
        return g.current_user

    user_id = session.get("user_id")
    if not user_id:
        g.current_user = None
        return None

    user = get_db().execute(
        "SELECT id, username, full_name, email, role, is_hod, is_active FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()

    if user is None or not user["is_active"]:
        session.clear()
        g.current_user = None
        return None

    g.current_user = user
    return user


def login_required(view_func):
    """Require any authenticated SyllabusSync user."""

    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if get_current_user() is None:
            flash("Please sign in to continue.", "warning")
            return redirect(url_for("auth.login"))
        return view_func(*args, **kwargs)

    return wrapped


def roles_required(*allowed_roles):
    """Enforce allowed roles on the backend."""

    def decorator(view_func):
        @wraps(view_func)
        def wrapped(*args, **kwargs):
            user = get_current_user()
            if user is None:
                flash("Please sign in to continue.", "warning")
                return redirect(url_for("auth.login"))
            if user["role"] not in allowed_roles:
                abort(403)
            return view_func(*args, **kwargs)

        return wrapped

    return decorator


def dashboard_url_for_role(role: str) -> str:
    """Return the landing dashboard URL for a given role."""
    if role == "student":
        return url_for("student_dashboard")
    if role == "teacher":
        return url_for("teacher_dashboard")
    if role == "admin":
        return url_for("admin_dashboard")
    return url_for("home")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Sign in to SyllabusSync."""
    if get_current_user() is not None:
        return redirect(dashboard_url_for_role(get_current_user()["role"]))

    if request.method == "POST":
        identifier = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if not identifier or not password:
            flash("Enter both username and password.", "danger")
            return render_template("login.html"), 400

        user = get_db().execute(
            "SELECT * FROM users WHERE username = ? OR email = ?",
            (identifier, identifier),
        ).fetchone()

        if user is None or not check_password_hash(user["password_hash"], password):
            flash("Invalid username or password.", "danger")
            return render_template("login.html"), 401

        if not user["is_active"]:
            flash("This account is inactive.", "danger")
            return render_template("login.html"), 403

        session.clear()
        session["user_id"] = user["id"]
        session["role"] = user["role"]
        flash(f"Welcome back, {user['full_name']}!", "success")
        return redirect(dashboard_url_for_role(user["role"]))

    return render_template("login.html")


@auth_bp.route("/sso")
def sso_login():
    """Verify a short-lived signed token from the EduSphere Portal (integrated mode only)."""
    token = request.args.get("token", "")
    secret = os.environ.get("EDUSPHERE_SSO_SECRET", "").strip()
    if not secret:
        secret_path = Path(__file__).resolve().parent.parent / "integration" / "portal" / "database" / ".sso_secret"
        if secret_path.exists():
            secret = secret_path.read_text(encoding="utf-8").strip()
    if not secret or not token:
        abort(403)

    serializer = URLSafeTimedSerializer(secret)
    try:
        payload = serializer.loads(token, salt="edusphere-sso-v1", max_age=60)
    except (BadSignature, SignatureExpired):
        abort(403)

    if payload.get("module") != "syllabussync":
        abort(403)

    user = get_db().execute(
        "SELECT * FROM users WHERE username = ? AND is_active = 1",
        (payload.get("target_username", ""),),
    ).fetchone()
    if user is None or user["role"] != payload.get("role"):
        abort(403)

    session.clear()
    session["user_id"] = user["id"]
    session["role"] = user["role"]
    session["portal_return_url"] = "/"
    return redirect(dashboard_url_for_role(user["role"]))


@auth_bp.route("/logout", methods=["POST"])
def logout():
    """Sign out safely via CSRF-protected POST."""
    portal_url = session.get("portal_return_url")
    session.clear()
    flash("You have been signed out.", "info")
    if portal_url:
        return redirect(portal_url)
    return redirect(url_for("home"))
