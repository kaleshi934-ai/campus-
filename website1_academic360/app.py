"""Main Flask entry point for Website 1: KTU Academic360."""

from flask import Flask, flash, redirect, render_template, request, url_for
from flask_wtf.csrf import CSRFProtect
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import generate_password_hash

from academic_logic import calculate_subject_attendance, calculate_subject_marks
from auth import auth_bp, dashboard_url_for_role, get_current_user, roles_required
from config import Config
from database.db import close_db, get_db, init_db, log_audit
from routes_academic import academic_bp
from routes_workflows import workflows_bp

csrf = CSRFProtect()


def create_app(test_config: dict | None = None) -> Flask:
    """Create and configure the KTU Academic360 Flask application."""
    app = Flask(__name__)
    app.config.from_object(Config)

    if test_config:
        app.config.update(test_config)

    app.wsgi_app = ProxyFix(app.wsgi_app, x_prefix=1)

    csrf.init_app(app)
    app.teardown_appcontext(close_db)
    app.register_blueprint(auth_bp)
    app.register_blueprint(academic_bp)
    app.register_blueprint(workflows_bp)

    init_db(app)

    @app.context_processor
    def inject_user():
        return {"current_user": get_current_user()}

    @app.route("/")
    def home():
        """Render the public home page."""
        user = get_current_user()
        dashboard_url = dashboard_url_for_role(user["role"]) if user else None
        return render_template("home.html", dashboard_url=dashboard_url)

    # ------------------------------------------------------------------
    # Student Routes (Core Foundation)
    # ------------------------------------------------------------------
    @app.route("/student/dashboard")
    @roles_required("student")
    def student_dashboard():
        user = get_current_user()
        db = get_db()
        profile = db.execute(
            """
            SELECT sp.register_number, sp.current_semester,
                   b.name AS batch_name, b.branch,
                   s.code AS scheme_code, s.name AS scheme_name,
                   s.min_attendance_percent, s.required_activity_points,
                   adv.full_name AS advisor_name
            FROM student_profiles sp
            JOIN batches b ON b.id = sp.batch_id
            JOIN schemes s ON s.id = b.scheme_id
            LEFT JOIN users adv ON adv.id = sp.advisor_id
            WHERE sp.user_id = ?
            """,
            (user["id"],),
        ).fetchone()

        subjects = db.execute(
            """
            SELECT sub.id, sub.code, sub.name, sub.semester, sub.scheme_id, sub.max_internal_marks,
                   fac.full_name AS faculty_name
            FROM enrollments e
            JOIN subjects sub ON sub.id = e.subject_id
            LEFT JOIN users fac ON fac.id = sub.faculty_id
            WHERE e.student_id = ?
            ORDER BY sub.code
            """,
            (user["id"],),
        ).fetchall()

        min_req = float(profile["min_attendance_percent"]) if profile else 75.0
        subject_cards = []
        for sub in subjects:
            att = calculate_subject_attendance(
                db, user["id"], sub["id"], sub["scheme_id"], min_required_percent=min_req
            )
            mks = calculate_subject_marks(db, user["id"], sub["id"], include_unpublished=False)
            subject_cards.append({"subject": sub, "attendance": att, "marks": mks})

        pending_corrections = db.execute(
            "SELECT COUNT(*) AS cnt FROM correction_requests WHERE student_id = ? AND status IN ('pending', 'clarification_requested')",
            (user["id"],),
        ).fetchone()["cnt"]

        activity_summary = db.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN status = 'approved' THEN COALESCE(approved_points, claimed_points) ELSE 0 END), 0) AS approved_pts,
                COALESCE(SUM(CASE WHEN status = 'pending' THEN claimed_points ELSE 0 END), 0) AS pending_pts
            FROM activity_submissions
            WHERE student_id = ?
            """,
            (user["id"],),
        ).fetchone()

        return render_template(
            "student_dashboard.html",
            profile=profile,
            subjects=subjects,
            subject_cards=subject_cards,
            pending_corrections=pending_corrections,
            activity_summary=activity_summary,
        )

    # ------------------------------------------------------------------
    # Faculty Routes (Core Foundation)
    # ------------------------------------------------------------------
    @app.route("/faculty/dashboard")
    @roles_required("faculty")
    def faculty_dashboard():
        user = get_current_user()
        db = get_db()

        assigned_subjects = db.execute(
            """
            SELECT sub.id, sub.code, sub.name, sub.semester, sub.branch,
                   s.code AS scheme_code,
                   (SELECT COUNT(*) FROM enrollments e WHERE e.subject_id = sub.id) AS student_count
            FROM subjects sub
            JOIN schemes s ON s.id = sub.scheme_id
            WHERE sub.faculty_id = ?
            ORDER BY sub.code
            """,
            (user["id"],),
        ).fetchall()

        pending_corrections = db.execute(
            """
            SELECT COUNT(*) AS cnt
            FROM correction_requests cr
            JOIN subjects sub ON sub.id = cr.subject_id
            WHERE sub.faculty_id = ? AND cr.status IN ('pending', 'clarification_requested')
            """,
            (user["id"],),
        ).fetchone()["cnt"]

        pending_activities = 0
        if user["is_advisor"]:
            pending_activities = db.execute(
                """
                SELECT COUNT(*) AS cnt
                FROM activity_submissions a
                JOIN student_profiles sp ON sp.user_id = a.student_id
                WHERE sp.advisor_id = ? AND a.status = 'pending'
                """,
                (user["id"],),
            ).fetchone()["cnt"]

        return render_template(
            "faculty_dashboard.html",
            assigned_subjects=assigned_subjects,
            pending_corrections=pending_corrections,
            pending_activities=pending_activities,
        )

    # ------------------------------------------------------------------
    # Admin Routes (Core Foundation + Configurable Academic Setup)
    # ------------------------------------------------------------------
    @app.route("/admin/dashboard")
    @roles_required("admin")
    def admin_dashboard():
        db = get_db()
        counts = {
            "students": db.execute("SELECT COUNT(*) AS cnt FROM users WHERE role = 'student'").fetchone()["cnt"],
            "faculty": db.execute("SELECT COUNT(*) AS cnt FROM users WHERE role = 'faculty'").fetchone()["cnt"],
            "schemes": db.execute("SELECT COUNT(*) AS cnt FROM schemes").fetchone()["cnt"],
            "batches": db.execute("SELECT COUNT(*) AS cnt FROM batches").fetchone()["cnt"],
            "subjects": db.execute("SELECT COUNT(*) AS cnt FROM subjects").fetchone()["cnt"],
        }
        recent_logs = db.execute(
            """
            SELECT al.created_at, al.entity_type, al.action, al.new_value, u.username AS actor_name
            FROM audit_logs al
            JOIN users u ON u.id = al.actor_id
            ORDER BY al.id DESC
            LIMIT 10
            """
        ).fetchall()
        return render_template("admin_dashboard.html", counts=counts, recent_logs=recent_logs)

    @app.route("/admin/manage", methods=["GET", "POST"])
    @roles_required("admin")
    def admin_manage():
        db = get_db()
        admin_user = get_current_user()

        if request.method == "POST":
            action = request.form.get("action", "")

            if action == "add_scheme":
                code = request.form.get("code", "").strip().upper()
                name = request.form.get("name", "").strip()
                description = request.form.get("description", "").strip()
                try:
                    min_att = float(request.form.get("min_attendance_percent", "75"))
                    req_pts = int(request.form.get("required_activity_points", "100"))
                except ValueError:
                    flash("Attendance percentage and activity points must be valid numbers.", "danger")
                    return redirect(url_for("admin_manage"))

                if not code or not name or not (0 <= min_att <= 100) or req_pts < 0:
                    flash("Please provide valid scheme details.", "danger")
                    return redirect(url_for("admin_manage"))

                exists = db.execute("SELECT id FROM schemes WHERE code = ?", (code,)).fetchone()
                if exists:
                    flash(f"Scheme code '{code}' already exists.", "danger")
                    return redirect(url_for("admin_manage"))

                cur = db.execute(
                    """
                    INSERT INTO schemes (code, name, description, min_attendance_percent, required_activity_points, is_sample)
                    VALUES (?, ?, ?, ?, ?, 0)
                    """,
                    (code, name, description, min_att, req_pts),
                )
                log_audit(db, admin_user["id"], "scheme", cur.lastrowid, "create", new_value=f"{code}: {name}")
                db.commit()
                flash(f"Scheme '{name}' added.", "success")

            elif action == "add_batch":
                name = request.form.get("name", "").strip()
                branch = request.form.get("branch", "").strip()
                scheme_id = request.form.get("scheme_id", "").strip()
                if not name or not branch or not scheme_id.isdigit():
                    flash("Please fill in batch name, branch, and scheme.", "danger")
                    return redirect(url_for("admin_manage"))

                exists = db.execute(
                    "SELECT id FROM batches WHERE name = ? AND branch = ?", (name, branch)
                ).fetchone()
                if exists:
                    flash("That batch and branch combination already exists.", "danger")
                    return redirect(url_for("admin_manage"))

                cur = db.execute(
                    "INSERT INTO batches (name, branch, scheme_id) VALUES (?, ?, ?)",
                    (name, branch, int(scheme_id)),
                )
                log_audit(db, admin_user["id"], "batch", cur.lastrowid, "create", new_value=f"{name} ({branch})")
                db.commit()
                flash(f"Batch '{name}' ({branch}) added.", "success")

            elif action == "add_subject":
                code = request.form.get("code", "").strip().upper()
                name = request.form.get("name", "").strip()
                branch = request.form.get("branch", "").strip()
                scheme_id = request.form.get("scheme_id", "").strip()
                faculty_id = request.form.get("faculty_id", "").strip()
                try:
                    semester = int(request.form.get("semester", "1"))
                    max_internal = float(request.form.get("max_internal_marks", "50"))
                except ValueError:
                    flash("Semester and max internal marks must be numeric.", "danger")
                    return redirect(url_for("admin_manage"))

                if not code or not name or not branch or not scheme_id.isdigit() or not (1 <= semester <= 8):
                    flash("Please complete all required subject fields.", "danger")
                    return redirect(url_for("admin_manage"))

                fac_val = int(faculty_id) if faculty_id.isdigit() else None
                exists = db.execute(
                    "SELECT id FROM subjects WHERE code = ? AND scheme_id = ?", (code, int(scheme_id))
                ).fetchone()
                if exists:
                    flash(f"Subject '{code}' already exists in that scheme.", "danger")
                    return redirect(url_for("admin_manage"))

                cur = db.execute(
                    """
                    INSERT INTO subjects (code, name, semester, branch, scheme_id, faculty_id, max_internal_marks)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (code, name, semester, branch, int(scheme_id), fac_val, max_internal),
                )
                log_audit(db, admin_user["id"], "subject", cur.lastrowid, "create", new_value=f"{code}: {name}")
                db.commit()
                flash(f"Subject '{code} - {name}' added.", "success")

            elif action == "add_faculty":
                username = request.form.get("username", "").strip()
                full_name = request.form.get("full_name", "").strip()
                email = request.form.get("email", "").strip().lower()
                password = request.form.get("password", "")
                is_advisor = 1 if request.form.get("is_advisor") == "1" else 0

                if not username or not full_name or "@" not in email or len(password) < 8:
                    flash("Provide valid username, full name, email, and an 8+ character password.", "danger")
                    return redirect(url_for("admin_manage"))

                dup = db.execute(
                    "SELECT id FROM users WHERE username = ? OR email = ?", (username, email)
                ).fetchone()
                if dup:
                    flash("Username or email already exists.", "danger")
                    return redirect(url_for("admin_manage"))

                cur = db.execute(
                    """
                    INSERT INTO users (username, full_name, email, password_hash, role, is_advisor)
                    VALUES (?, ?, ?, ?, 'faculty', ?)
                    """,
                    (username, full_name, email, generate_password_hash(password), is_advisor),
                )
                log_audit(db, admin_user["id"], "user", cur.lastrowid, "create_faculty", new_value=username)
                db.commit()
                flash(f"Faculty account '{full_name}' created.", "success")

            return redirect(url_for("admin_manage"))

        schemes = db.execute("SELECT * FROM schemes ORDER BY id DESC").fetchall()
        batches = db.execute(
            """
            SELECT b.*, s.code AS scheme_code
            FROM batches b JOIN schemes s ON s.id = b.scheme_id
            ORDER BY b.id DESC
            """
        ).fetchall()
        subjects = db.execute(
            """
            SELECT sub.*, s.code AS scheme_code, u.full_name AS faculty_name
            FROM subjects sub
            JOIN schemes s ON s.id = sub.scheme_id
            LEFT JOIN users u ON u.id = sub.faculty_id
            ORDER BY sub.semester, sub.code
            """
        ).fetchall()
        faculty_list = db.execute(
            "SELECT id, username, full_name, email, is_advisor FROM users WHERE role = 'faculty' ORDER BY full_name"
        ).fetchall()

        return render_template(
            "admin_manage.html",
            schemes=schemes,
            batches=batches,
            subjects=subjects,
            faculty_list=faculty_list,
        )

    @app.errorhandler(403)
    def forbidden(_error):
        return render_template("error.html", code=403, message="You do not have permission to access this page."), 403

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("error.html", code=404, message="The page you requested was not found."), 404

    return app


app = create_app()

if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=app.config["PORT"],
        debug=app.config["DEBUG"],
    )
