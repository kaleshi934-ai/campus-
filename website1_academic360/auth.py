"""Authentication, registration, and role-based access control for KTU Academic360."""

from functools import wraps
import os
from pathlib import Path
import re
from flask import Blueprint, abort, flash, g, redirect, render_template, request, session, url_for
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

from database.db import get_db, log_audit

auth_bp = Blueprint("auth", __name__)

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,30}$")


def get_current_user():
    """Load the currently signed-in active user from SQLite into flask.g."""
    if hasattr(g, "current_user"):
        return g.current_user

    user_id = session.get("user_id")
    if not user_id:
        g.current_user = None
        return None

    db = get_db()
    user = db.execute(
        "SELECT id, username, full_name, email, role, is_advisor, is_active FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()

    if user is None or not user["is_active"]:
        session.clear()
        g.current_user = None
        return None

    g.current_user = user
    return user


def login_required(view_func):
    """Require a signed-in user before accessing a route."""

    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if get_current_user() is None:
            flash("Please sign in to access that page.", "warning")
            return redirect(url_for("auth.login"))
        return view_func(*args, **kwargs)

    return wrapped


def roles_required(*allowed_roles):
    """Require the signed-in user to hold one of the specified roles on the backend."""

    def decorator(view_func):
        @wraps(view_func)
        def wrapped(*args, **kwargs):
            user = get_current_user()
            if user is None:
                flash("Please sign in to access that page.", "warning")
                return redirect(url_for("auth.login"))
            if user["role"] not in allowed_roles:
                abort(403)
            return view_func(*args, **kwargs)

        return wrapped

    return decorator


def dashboard_url_for_role(role: str) -> str:
    """Return the home dashboard URL for a given user role."""
    if role == "student":
        return url_for("student_dashboard")
    if role == "faculty":
        return url_for("faculty_dashboard")
    if role == "admin":
        return url_for("admin_dashboard")
    return url_for("home")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Sign in using username (or email) and password."""
    if get_current_user() is not None:
        return redirect(dashboard_url_for_role(get_current_user()["role"]))

    if request.method == "POST":
        identifier = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        if not identifier or not password:
            flash("Please enter both username and password.", "danger")
            return render_template("login.html"), 400

        db = get_db()
        user = db.execute(
            "SELECT * FROM users WHERE username = ? OR email = ?",
            (identifier, identifier),
        ).fetchone()

        if user is None or not check_password_hash(user["password_hash"], password):
            flash("Invalid username or password.", "danger")
            return render_template("login.html"), 401

        if not user["is_active"]:
            flash("This account is inactive. Please contact the administrator.", "danger")
            return render_template("login.html"), 403

        session.clear()
        session["user_id"] = user["id"]
        session["role"] = user["role"]
        flash(f"Welcome back, {user['full_name']}!", "success")
        return redirect(dashboard_url_for_role(user["role"]))

    return render_template("login.html")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Register a new student account (faculty/admin accounts are created by Admin)."""
    if get_current_user() is not None:
        return redirect(dashboard_url_for_role(get_current_user()["role"]))

    db = get_db()
    batches = db.execute(
        """
        SELECT b.id, b.name, b.branch, s.name AS scheme_name
        FROM batches b
        JOIN schemes s ON s.id = b.scheme_id
        ORDER BY b.name DESC, b.branch
        """
    ).fetchall()

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        register_number = request.form.get("register_number", "").strip().upper()
        batch_id = request.form.get("batch_id", "").strip()
        semester_raw = request.form.get("semester", "1").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        errors = []
        if not USERNAME_RE.match(username):
            errors.append("Username must be 3-30 characters (letters, numbers, _, ., -).")
        if len(full_name) < 2:
            errors.append("Full name is required.")
        if "@" not in email or "." not in email:
            errors.append("Please provide a valid email address.")
        if len(register_number) < 4:
            errors.append("Register number must be at least 4 characters.")
        if len(password) < 8:
            errors.append("Password must be at least 8 characters long.")
        if password != confirm_password:
            errors.append("Passwords do not match.")

        try:
            semester = int(semester_raw)
            if not 1 <= semester <= 8:
                errors.append("Semester must be between 1 and 8.")
        except ValueError:
            semester = 1
            errors.append("Semester must be a number.")

        batch_row = None
        if batch_id.isdigit():
            batch_row = db.execute("SELECT id FROM batches WHERE id = ?", (int(batch_id),)).fetchone()
        if batch_row is None:
            errors.append("Please select a valid admission batch.")

        if not errors:
            duplicate = db.execute(
                "SELECT id FROM users WHERE username = ? OR email = ?",
                (username, email),
            ).fetchone()
            dup_reg = db.execute(
                "SELECT user_id FROM student_profiles WHERE register_number = ?",
                (register_number,),
            ).fetchone()
            if duplicate or dup_reg:
                errors.append("Username, email, or register number is already registered.")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template("register.html", batches=batches), 400

        cur = db.execute(
            """
            INSERT INTO users (username, full_name, email, password_hash, role, is_advisor)
            VALUES (?, ?, ?, ?, 'student', 0)
            """,
            (username, full_name, email, generate_password_hash(password)),
        )
        new_user_id = cur.lastrowid

        db.execute(
            """
            INSERT INTO student_profiles (user_id, register_number, batch_id, current_semester)
            VALUES (?, ?, ?, ?)
            """,
            (new_user_id, register_number, batch_row["id"], semester),
        )

        log_audit(
            db,
            actor_id=new_user_id,
            entity_type="user",
            entity_id=new_user_id,
            action="student_self_register",
            new_value=f"username={username}, reg={register_number}",
            reason="Student registration via /register",
        )
        db.commit()

        flash("Account created! Please sign in with your new credentials.", "success")
        return redirect(url_for("auth.login"))

    return render_template("register.html", batches=batches)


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

    if payload.get("module") != "academic360":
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
    """Sign out the current user safely via POST."""
    portal_url = session.get("portal_return_url")
    session.clear()
    flash("You have been signed out.", "info")
    if portal_url:
        return redirect(portal_url)
    return redirect(url_for("home"))
