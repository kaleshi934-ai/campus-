"""Authentication and explicit module authorization for the EduSphere Portal."""

from functools import wraps
from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from database.db import get_db, log_portal_event

auth_bp = Blueprint("auth", __name__)


def get_current_portal_user():
    """Return signed-in portal user row or None."""
    if hasattr(g, "portal_user"):
        return g.portal_user
    uid = session.get("portal_user_id")
    if not uid:
        g.portal_user = None
        return None
    user = get_db().execute(
        "SELECT id, username, full_name, email, institution_type, is_active FROM portal_users WHERE id = ?",
        (uid,),
    ).fetchone()
    if user is None or not user["is_active"]:
        session.clear()
        g.portal_user = None
        return None
    g.portal_user = user
    return user


def get_user_memberships(portal_user_id: int) -> dict:
    """Return dict keyed by module_key for modules the user is explicitly authorized to access."""
    rows = get_db().execute(
        "SELECT * FROM module_memberships WHERE portal_user_id = ? ORDER BY module_key",
        (portal_user_id,),
    ).fetchall()
    return {r["module_key"]: r for r in rows}


def portal_login_required(view_func):
    """Require an authenticated EduSphere portal session."""

    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if get_current_portal_user() is None:
            flash("Please sign in to EduSphere to access your workspaces.", "warning")
            return redirect(url_for("auth.login"))
        return view_func(*args, **kwargs)

    return wrapped


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Unified EduSphere portal sign-in."""
    if get_current_portal_user() is not None:
        return redirect(url_for("workspaces"))

    if request.method == "POST":
        identifier = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if not identifier or not password:
            flash("Enter both username and password.", "danger")
            return render_template("login.html"), 400

        db = get_db()
        user = db.execute(
            "SELECT * FROM portal_users WHERE username = ? OR email = ?",
            (identifier, identifier),
        ).fetchone()

        if user is None or not check_password_hash(user["password_hash"], password):
            flash("Invalid EduSphere username or password.", "danger")
            return render_template("login.html"), 401

        if not user["is_active"]:
            flash("This EduSphere account is inactive.", "danger")
            return render_template("login.html"), 403

        session.clear()
        session["portal_user_id"] = user["id"]
        log_portal_event(db, user["id"], "login", f"username={user['username']}")
        db.commit()
        flash(f"Signed in to EduSphere as {user['full_name']}.", "success")
        return redirect(url_for("workspaces"))

    return render_template("login.html")


@auth_bp.route("/logout", methods=["POST"])
def logout():
    """Sign out from EduSphere and clear all module session cookies."""
    user = get_current_portal_user()
    if user:
        db = get_db()
        log_portal_event(db, user["id"], "logout", f"username={user['username']}")
        db.commit()
    session.clear()
    flash("You have signed out of EduSphere.", "info")
    resp = redirect(url_for("home"))
    for cookie_name in ("academic360_session", "teachmate_session", "syllabussync_session"):
        resp.delete_cookie(cookie_name, path="/")
    return resp
