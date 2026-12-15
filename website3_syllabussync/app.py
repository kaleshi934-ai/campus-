"""Main Flask entry point for Website 3: SyllabusSync (Standalone Port 5003)."""

from flask import Flask, flash, redirect, render_template, request, url_for
from flask_wtf.csrf import CSRFProtect
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import generate_password_hash

from auth import auth_bp, dashboard_url_for_role, get_current_user, roles_required
from config import Config
from database.db import close_db, get_db, init_db, log_audit
from routes_syllabus import syllabus_bp
from syllabus_logic import get_subject_progress

csrf = CSRFProtect()


def create_app(test_config: dict | None = None) -> Flask:
    """Create and configure the standalone SyllabusSync Flask application."""
    app = Flask(__name__)
    app.config.from_object(Config)

    if test_config:
        app.config.update(test_config)

    app.wsgi_app = ProxyFix(app.wsgi_app, x_prefix=1)

    csrf.init_app(app)
    app.teardown_appcontext(close_db)
    app.register_blueprint(auth_bp)
    app.register_blueprint(syllabus_bp)

    init_db(app)

    @app.context_processor
    def inject_user():
        return {"current_user": get_current_user()}

    @app.route("/")
    def home():
        user = get_current_user()
        dashboard_url = dashboard_url_for_role(user["role"]) if user else None
        return render_template("home.html", dashboard_url=dashboard_url)

    # ------------------------------------------------------------------
    # Student Dashboard
    # ------------------------------------------------------------------
    @app.route("/student/dashboard")
    @roles_required("student")
    def student_dashboard():
        user = get_current_user()
        db = get_db()
        subjects = db.execute(
            """
            SELECT sub.*, u.full_name AS teacher_name
            FROM enrollments e
            JOIN subjects sub ON sub.id = e.subject_id
            LEFT JOIN users u ON u.id = sub.teacher_id
            WHERE e.student_id = ?
            ORDER BY sub.code
            """,
            (user["id"],),
        ).fetchall()

        cards = [
            {"subject": sub, "progress": get_subject_progress(db, sub["id"], student_id=user["id"])}
            for sub in subjects
        ]
        return render_template("student_dashboard.html", cards=cards)

    # ------------------------------------------------------------------
    # Teacher Dashboard
    # ------------------------------------------------------------------
    @app.route("/teacher/dashboard")
    @roles_required("teacher")
    def teacher_dashboard():
        user = get_current_user()
        db = get_db()
        subjects = db.execute(
            "SELECT * FROM subjects WHERE teacher_id = ? ORDER BY code",
            (user["id"],),
        ).fetchall()

        cards = [
            {"subject": sub, "progress": get_subject_progress(db, sub["id"])}
            for sub in subjects
        ]
        return render_template("teacher_dashboard.html", cards=cards)

    # ------------------------------------------------------------------
    # Admin / HOD Dashboard & Official Syllabus Management
    # ------------------------------------------------------------------
    @app.route("/admin/dashboard")
    @roles_required("admin")
    def admin_dashboard():
        db = get_db()
        subjects = db.execute(
            """
            SELECT sub.*, u.full_name AS teacher_name
            FROM subjects sub LEFT JOIN users u ON u.id = sub.teacher_id
            ORDER BY sub.code
            """
        ).fetchall()
        subject_progress = [
            {"subject": sub, "progress": get_subject_progress(db, sub["id"])}
            for sub in subjects
        ]
        counts = {
            "subjects": len(subjects),
            "teachers": db.execute("SELECT COUNT(*) AS cnt FROM users WHERE role = 'teacher'").fetchone()["cnt"],
            "students": db.execute("SELECT COUNT(*) AS cnt FROM users WHERE role = 'student'").fetchone()["cnt"],
            "notes": db.execute("SELECT COUNT(*) AS cnt FROM topic_notes").fetchone()["cnt"],
        }
        return render_template("admin_dashboard.html", counts=counts, subject_progress=subject_progress)

    @app.route("/admin/manage", methods=["GET", "POST"])
    @roles_required("admin")
    def admin_manage():
        db = get_db()
        admin_user = get_current_user()

        if request.method == "POST":
            action = request.form.get("action", "")

            if action == "add_subject":
                code = request.form.get("code", "").strip().upper()
                name = request.form.get("name", "").strip()
                dept = request.form.get("department", "Computer Science").strip()
                teacher_id = request.form.get("teacher_id", "").strip()
                try:
                    sem = int(request.form.get("semester", "1"))
                except ValueError:
                    sem = 1

                if not code or not name or not (1 <= sem <= 8):
                    flash("Provide valid subject code, name, and semester (1–8).", "danger")
                    return redirect(url_for("admin_manage"))

                if db.execute("SELECT id FROM subjects WHERE code = ?", (code,)).fetchone():
                    flash(f"Subject '{code}' already exists.", "danger")
                    return redirect(url_for("admin_manage"))

                tid = int(teacher_id) if teacher_id.isdigit() else None
                cur = db.execute(
                    "INSERT INTO subjects (code, name, semester, department, teacher_id) VALUES (?, ?, ?, ?, ?)",
                    (code, name, sem, dept, tid),
                )
                sub_id = cur.lastrowid
                db.execute(
                    """
                    INSERT INTO syllabus_versions (subject_id, version_label, change_summary, is_active, created_by)
                    VALUES (?, 'v1.0', 'Initial official syllabus', 1, ?)
                    """,
                    (sub_id, admin_user["id"]),
                )
                log_audit(db, admin_user["id"], "subject", sub_id, "create", new_value=f"{code}: {name}")
                db.commit()
                flash(f"Subject '{code}' and initial syllabus version v1.0 created.", "success")

            elif action == "add_version":
                subject_id = request.form.get("subject_id", "").strip()
                label = request.form.get("version_label", "").strip()
                summary = request.form.get("change_summary", "").strip()
                if not subject_id.isdigit() or not label:
                    flash("Select subject and version label.", "danger")
                    return redirect(url_for("admin_manage"))

                dup = db.execute(
                    "SELECT id FROM syllabus_versions WHERE subject_id = ? AND version_label = ?",
                    (int(subject_id), label),
                ).fetchone()
                if dup:
                    flash("That syllabus version already exists for this subject.", "danger")
                    return redirect(url_for("admin_manage"))

                db.execute("UPDATE syllabus_versions SET is_active = 0 WHERE subject_id = ?", (int(subject_id),))
                cur = db.execute(
                    """
                    INSERT INTO syllabus_versions (subject_id, version_label, change_summary, is_active, created_by)
                    VALUES (?, ?, ?, 1, ?)
                    """,
                    (int(subject_id), label, summary, admin_user["id"]),
                )
                log_audit(db, admin_user["id"], "syllabus_version", cur.lastrowid, "create", new_value=label, reason=summary)
                db.commit()
                flash(f"Syllabus version '{label}' created and set active.", "success")

            elif action == "add_module":
                version_id = request.form.get("version_id", "").strip()
                title = request.form.get("title", "").strip()
                try:
                    mod_num = int(request.form.get("module_number", "1"))
                except ValueError:
                    mod_num = 0
                if not version_id.isdigit() or not title or mod_num < 1:
                    flash("Select syllabus version, module number, and title.", "danger")
                    return redirect(url_for("admin_manage"))

                dup = db.execute(
                    "SELECT id FROM modules WHERE version_id = ? AND module_number = ?",
                    (int(version_id), mod_num),
                ).fetchone()
                if dup:
                    flash(f"Module {mod_num} already exists in that syllabus version.", "danger")
                    return redirect(url_for("admin_manage"))

                cur = db.execute(
                    "INSERT INTO modules (version_id, module_number, title) VALUES (?, ?, ?)",
                    (int(version_id), mod_num, title),
                )
                log_audit(db, admin_user["id"], "module", cur.lastrowid, "create", new_value=f"M{mod_num}: {title}")
                db.commit()
                flash(f"Module {mod_num} added.", "success")

            elif action == "add_topic":
                module_id = request.form.get("module_id", "").strip()
                title = request.form.get("title", "").strip()
                subtopics = request.form.get("subtopics", "").strip()
                try:
                    order_num = int(request.form.get("topic_order", "1"))
                except ValueError:
                    order_num = 1
                if not module_id.isdigit() or not title or order_num < 1:
                    flash("Select module, order number, and topic title.", "danger")
                    return redirect(url_for("admin_manage"))

                cur = db.execute(
                    "INSERT INTO topics (module_id, topic_order, title, subtopics, status) VALUES (?, ?, ?, ?, 'not_started')",
                    (int(module_id), order_num, title, subtopics),
                )
                log_audit(db, admin_user["id"], "topic", cur.lastrowid, "create", new_value=title)
                db.commit()
                flash(f"Topic '{title}' added.", "success")

            elif action == "enroll_student":
                student_id = request.form.get("student_id", "").strip()
                subject_id = request.form.get("subject_id", "").strip()
                if student_id.isdigit() and subject_id.isdigit():
                    db.execute(
                        "INSERT OR IGNORE INTO enrollments (student_id, subject_id) VALUES (?, ?)",
                        (int(student_id), int(subject_id)),
                    )
                    log_audit(db, admin_user["id"], "enrollment", int(student_id), "enroll", new_value=f"subject={subject_id}")
                    db.commit()
                    flash("Student enrolled.", "success")

            elif action == "add_user":
                username = request.form.get("username", "").strip()
                full_name = request.form.get("full_name", "").strip()
                email = request.form.get("email", "").strip().lower()
                role = request.form.get("role", "student").strip()
                password = request.form.get("password", "")
                if not username or not full_name or "@" not in email or role not in {"student", "teacher"} or len(password) < 8:
                    flash("Provide valid user details and an 8+ char password.", "danger")
                    return redirect(url_for("admin_manage"))
                if db.execute("SELECT id FROM users WHERE username = ? OR email = ?", (username, email)).fetchone():
                    flash("Username or email already exists.", "danger")
                    return redirect(url_for("admin_manage"))
                cur = db.execute(
                    "INSERT INTO users (username, full_name, email, password_hash, role) VALUES (?, ?, ?, ?, ?)",
                    (username, full_name, email, generate_password_hash(password), role),
                )
                log_audit(db, admin_user["id"], "user", cur.lastrowid, "create", new_value=f"{username} ({role})")
                db.commit()
                flash(f"{role.capitalize()} '{full_name}' added.", "success")

            return redirect(url_for("admin_manage"))

        subjects = db.execute(
            """
            SELECT sub.*, u.full_name AS teacher_name
            FROM subjects sub LEFT JOIN users u ON u.id = sub.teacher_id
            ORDER BY sub.code
            """
        ).fetchall()
        versions = db.execute(
            """
            SELECT sv.*, sub.code AS subject_code
            FROM syllabus_versions sv JOIN subjects sub ON sub.id = sv.subject_id
            ORDER BY sub.code, sv.id DESC
            """
        ).fetchall()
        modules = db.execute(
            """
            SELECT m.*, sv.version_label, sub.code AS subject_code
            FROM modules m
            JOIN syllabus_versions sv ON sv.id = m.version_id
            JOIN subjects sub ON sub.id = sv.subject_id
            ORDER BY sub.code, m.module_number
            """
        ).fetchall()
        teachers = db.execute("SELECT id, full_name FROM users WHERE role = 'teacher' ORDER BY full_name").fetchall()
        students = db.execute("SELECT id, username, full_name FROM users WHERE role = 'student' ORDER BY username").fetchall()

        return render_template(
            "admin_manage.html",
            subjects=subjects,
            versions=versions,
            modules=modules,
            teachers=teachers,
            students=students,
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
