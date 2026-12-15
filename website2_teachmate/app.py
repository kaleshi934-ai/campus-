"""Main Flask entry point for Website 2: TeachMate (Standalone Port 5002)."""

from flask import Flask, flash, redirect, render_template, request, url_for
from flask_wtf.csrf import CSRFProtect
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import generate_password_hash

from auth import auth_bp, dashboard_url_for_role, get_current_user, roles_required
from config import Config
from database.db import close_db, get_db, init_db, log_audit
from routes_substitutions import sub_bp

csrf = CSRFProtect()

DAY_NAMES = {
    1: "Monday",
    2: "Tuesday",
    3: "Wednesday",
    4: "Thursday",
    5: "Friday",
}


def create_app(test_config: dict | None = None) -> Flask:
    """Create and configure the standalone TeachMate Flask application."""
    app = Flask(__name__)
    app.config.from_object(Config)

    if test_config:
        app.config.update(test_config)

    app.wsgi_app = ProxyFix(app.wsgi_app, x_prefix=1)

    csrf.init_app(app)
    app.teardown_appcontext(close_db)
    app.register_blueprint(auth_bp)
    app.register_blueprint(sub_bp)

    init_db(app)

    @app.context_processor
    def inject_globals():
        return {"current_user": get_current_user(), "day_names": DAY_NAMES}

    @app.route("/")
    def home():
        user = get_current_user()
        dashboard_url = dashboard_url_for_role(user["role"]) if user else None
        return render_template("home.html", dashboard_url=dashboard_url)

    # ------------------------------------------------------------------
    # Teacher Routes (Phase 1: Dashboard, Profile & Competencies, Timetable)
    # ------------------------------------------------------------------
    @app.route("/teacher/dashboard")
    @roles_required("teacher")
    def teacher_dashboard():
        user = get_current_user()
        db = get_db()
        profile = db.execute(
            "SELECT * FROM teacher_profiles WHERE user_id = ?", (user["id"],)
        ).fetchone()
        competencies = db.execute(
            """
            SELECT s.code, s.name, tc.expertise_level
            FROM teacher_competencies tc
            JOIN subjects s ON s.id = tc.subject_id
            WHERE tc.teacher_id = ?
            ORDER BY tc.expertise_level, s.name
            """,
            (user["id"],),
        ).fetchall()
        weekly_periods = db.execute(
            "SELECT COUNT(*) AS cnt FROM timetable_slots WHERE teacher_id = ?", (user["id"],)
        ).fetchone()["cnt"]
        open_vacancies = db.execute(
            "SELECT COUNT(*) AS cnt FROM vacant_periods WHERE status = 'open'"
        ).fetchone()["cnt"]
        my_substitutions = db.execute(
            "SELECT COUNT(*) AS cnt FROM substitute_assignments WHERE substitute_teacher_id = ?",
            (user["id"],),
        ).fetchone()["cnt"]

        return render_template(
            "teacher_dashboard.html",
            profile=profile,
            competencies=competencies,
            weekly_periods=weekly_periods,
            open_vacancies=open_vacancies,
            my_substitutions=my_substitutions,
        )

    @app.route("/teacher/timetable")
    @roles_required("teacher")
    def teacher_timetable():
        user = get_current_user()
        db = get_db()
        slots = db.execute(
            """
            SELECT ts.day_of_week, ts.period_number, sc.name AS class_name, s.code AS subject_code, s.name AS subject_name
            FROM timetable_slots ts
            JOIN school_classes sc ON sc.id = ts.class_id
            JOIN subjects s ON s.id = ts.subject_id
            WHERE ts.teacher_id = ?
            ORDER BY ts.day_of_week, ts.period_number
            """,
            (user["id"],),
        ).fetchall()
        return render_template("teacher_timetable.html", slots=slots)

    # ------------------------------------------------------------------
    # School Admin Routes (Phase 1: Dashboard, Teachers, Timetable & Rules)
    # ------------------------------------------------------------------
    @app.route("/admin/dashboard")
    @roles_required("admin")
    def admin_dashboard():
        db = get_db()
        counts = {
            "teachers": db.execute("SELECT COUNT(*) AS cnt FROM users WHERE role = 'teacher'").fetchone()["cnt"],
            "subjects": db.execute("SELECT COUNT(*) AS cnt FROM subjects").fetchone()["cnt"],
            "classes": db.execute("SELECT COUNT(*) AS cnt FROM school_classes").fetchone()["cnt"],
            "timetable_slots": db.execute("SELECT COUNT(*) AS cnt FROM timetable_slots").fetchone()["cnt"],
            "open_vacancies": db.execute("SELECT COUNT(*) AS cnt FROM vacant_periods WHERE status = 'open'").fetchone()["cnt"],
        }
        recent_logs = db.execute(
            """
            SELECT al.created_at, al.entity_type, al.action, al.new_value, u.username AS actor_name
            FROM audit_logs al JOIN users u ON u.id = al.actor_id
            ORDER BY al.id DESC LIMIT 10
            """
        ).fetchall()
        return render_template("admin_dashboard.html", counts=counts, recent_logs=recent_logs)

    @app.route("/admin/teachers", methods=["GET", "POST"])
    @roles_required("admin")
    def admin_teachers():
        db = get_db()
        admin_user = get_current_user()

        if request.method == "POST":
            action = request.form.get("action", "")

            if action == "add_teacher":
                username = request.form.get("username", "").strip()
                full_name = request.form.get("full_name", "").strip()
                email = request.form.get("email", "").strip().lower()
                employee_code = request.form.get("employee_code", "").strip().upper()
                department = request.form.get("department", "").strip()
                password = request.form.get("password", "")

                if not username or not full_name or "@" not in email or not employee_code or len(password) < 8:
                    flash("Fill in username, full name, email, employee code, and an 8+ char password.", "danger")
                    return redirect(url_for("admin_teachers"))

                dup_user = db.execute(
                    "SELECT id FROM users WHERE username = ? OR email = ?", (username, email)
                ).fetchone()
                dup_emp = db.execute(
                    "SELECT user_id FROM teacher_profiles WHERE employee_code = ?", (employee_code,)
                ).fetchone()
                if dup_user or dup_emp:
                    flash("Username, email, or employee code already exists.", "danger")
                    return redirect(url_for("admin_teachers"))

                cur = db.execute(
                    """
                    INSERT INTO users (username, full_name, email, password_hash, role, is_hod)
                    VALUES (?, ?, ?, ?, 'teacher', 0)
                    """,
                    (username, full_name, email, generate_password_hash(password)),
                )
                teacher_id = cur.lastrowid
                db.execute(
                    """
                    INSERT INTO teacher_profiles (user_id, employee_code, department)
                    VALUES (?, ?, ?)
                    """,
                    (teacher_id, employee_code, department or "General"),
                )
                log_audit(db, admin_user["id"], "teacher", teacher_id, "create", new_value=f"{username} ({employee_code})")
                db.commit()
                flash(f"Teacher '{full_name}' added.", "success")

            elif action == "add_subject":
                code = request.form.get("code", "").strip().upper()
                name = request.form.get("name", "").strip()
                if not code or not name:
                    flash("Provide both subject code and name.", "danger")
                    return redirect(url_for("admin_teachers"))
                if db.execute("SELECT id FROM subjects WHERE code = ?", (code,)).fetchone():
                    flash(f"Subject code '{code}' already exists.", "danger")
                    return redirect(url_for("admin_teachers"))
                cur = db.execute("INSERT INTO subjects (code, name) VALUES (?, ?)", (code, name))
                log_audit(db, admin_user["id"], "subject", cur.lastrowid, "create", new_value=f"{code}: {name}")
                db.commit()
                flash(f"Subject '{name}' added.", "success")

            elif action == "add_competency":
                teacher_id = request.form.get("teacher_id", "").strip()
                subject_id = request.form.get("subject_id", "").strip()
                expertise = request.form.get("expertise_level", "primary").strip()
                if not teacher_id.isdigit() or not subject_id.isdigit() or expertise not in {"primary", "secondary"}:
                    flash("Select teacher, subject, and expertise level.", "danger")
                    return redirect(url_for("admin_teachers"))

                existing = db.execute(
                    "SELECT id FROM teacher_competencies WHERE teacher_id = ? AND subject_id = ?",
                    (int(teacher_id), int(subject_id)),
                ).fetchone()
                if existing:
                    db.execute(
                        "UPDATE teacher_competencies SET expertise_level = ? WHERE id = ?",
                        (expertise, existing["id"]),
                    )
                else:
                    db.execute(
                        "INSERT INTO teacher_competencies (teacher_id, subject_id, expertise_level) VALUES (?, ?, ?)",
                        (int(teacher_id), int(subject_id), expertise),
                    )
                log_audit(
                    db, admin_user["id"], "competency", int(teacher_id), "assign_subject",
                    new_value=f"subject={subject_id}, level={expertise}",
                )
                db.commit()
                flash("Teacher subject eligibility updated.", "success")

            return redirect(url_for("admin_teachers"))

        teachers = db.execute(
            """
            SELECT u.id, u.username, u.full_name, u.email, tp.employee_code, tp.department
            FROM users u
            LEFT JOIN teacher_profiles tp ON tp.user_id = u.id
            WHERE u.role = 'teacher'
            ORDER BY u.full_name
            """
        ).fetchall()
        subjects = db.execute("SELECT * FROM subjects ORDER BY code").fetchall()
        competencies = db.execute(
            """
            SELECT tc.id, u.full_name AS teacher_name, s.code AS subject_code, s.name AS subject_name, tc.expertise_level
            FROM teacher_competencies tc
            JOIN users u ON u.id = tc.teacher_id
            JOIN subjects s ON s.id = tc.subject_id
            ORDER BY u.full_name, tc.expertise_level
            """
        ).fetchall()

        return render_template(
            "admin_teachers.html",
            teachers=teachers,
            subjects=subjects,
            competencies=competencies,
        )

    @app.route("/admin/timetable", methods=["GET", "POST"])
    @roles_required("admin")
    def admin_timetable():
        db = get_db()
        admin_user = get_current_user()

        if request.method == "POST":
            action = request.form.get("action", "")

            if action == "add_class":
                name = request.form.get("name", "").strip()
                if not name:
                    flash("Enter a class name (e.g. Grade 7A).", "danger")
                    return redirect(url_for("admin_timetable"))
                if db.execute("SELECT id FROM school_classes WHERE name = ?", (name,)).fetchone():
                    flash("That class already exists.", "danger")
                    return redirect(url_for("admin_timetable"))
                cur = db.execute("INSERT INTO school_classes (name) VALUES (?)", (name,))
                log_audit(db, admin_user["id"], "class", cur.lastrowid, "create", new_value=name)
                db.commit()
                flash(f"Class '{name}' added.", "success")

            elif action == "add_slot":
                day_raw = request.form.get("day_of_week", "").strip()
                period_raw = request.form.get("period_number", "").strip()
                class_id = request.form.get("class_id", "").strip()
                subject_id = request.form.get("subject_id", "").strip()
                teacher_id = request.form.get("teacher_id", "").strip()

                if not (day_raw.isdigit() and period_raw.isdigit() and class_id.isdigit() and subject_id.isdigit() and teacher_id.isdigit()):
                    flash("Select valid day, period, class, subject, and teacher.", "danger")
                    return redirect(url_for("admin_timetable"))

                day_num = int(day_raw)
                period_num = int(period_raw)
                if not (1 <= day_num <= 5 and 1 <= period_num <= 8):
                    flash("Day must be 1–5 (Mon–Fri) and Period 1–8.", "danger")
                    return redirect(url_for("admin_timetable"))

                # Prevent double-booking a class or teacher in the same day & period
                class_busy = db.execute(
                    "SELECT id FROM timetable_slots WHERE day_of_week = ? AND period_number = ? AND class_id = ?",
                    (day_num, period_num, int(class_id)),
                ).fetchone()
                if class_busy:
                    flash("That class already has a subject scheduled in that period.", "danger")
                    return redirect(url_for("admin_timetable"))

                teacher_busy = db.execute(
                    "SELECT id FROM timetable_slots WHERE day_of_week = ? AND period_number = ? AND teacher_id = ?",
                    (day_num, period_num, int(teacher_id)),
                ).fetchone()
                if teacher_busy:
                    flash("That teacher is already assigned to another class in that period.", "danger")
                    return redirect(url_for("admin_timetable"))

                cur = db.execute(
                    """
                    INSERT INTO timetable_slots (day_of_week, period_number, class_id, subject_id, teacher_id)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (day_num, period_num, int(class_id), int(subject_id), int(teacher_id)),
                )
                log_audit(
                    db, admin_user["id"], "timetable_slot", cur.lastrowid, "create",
                    new_value=f"day={day_num}, period={period_num}, class={class_id}, teacher={teacher_id}",
                )
                db.commit()
                flash("Timetable slot added.", "success")

            elif action == "update_rules":
                try:
                    max_day = int(request.form.get("max_periods_per_day", "5"))
                    max_week = int(request.form.get("max_substitutions_per_week", "4"))
                    bonus = int(request.form.get("prefer_same_subject_bonus", "30"))
                except ValueError:
                    flash("Rule limits must be whole numbers.", "danger")
                    return redirect(url_for("admin_timetable"))

                allow_override = 1 if request.form.get("allow_admin_override") == "1" else 0
                allow_withdraw = 1 if request.form.get("allow_volunteer_withdraw") == "1" else 0

                if max_day < 1 or max_day > 8 or max_week < 0 or bonus < 0:
                    flash("Provide valid positive rule thresholds.", "danger")
                    return redirect(url_for("admin_timetable"))

                db.execute(
                    """
                    UPDATE school_rules
                    SET max_periods_per_day = ?, max_substitutions_per_week = ?,
                        prefer_same_subject_bonus = ?, allow_admin_override = ?,
                        allow_volunteer_withdraw = ?, is_sample = 0, updated_at = CURRENT_TIMESTAMP
                    WHERE id = (SELECT id FROM school_rules ORDER BY id LIMIT 1)
                    """,
                    (max_day, max_week, bonus, allow_override, allow_withdraw),
                )
                log_audit(
                    db, admin_user["id"], "school_rules", 1, "update",
                    new_value=f"max_day={max_day}, max_week_sub={max_week}, subject_bonus={bonus}",
                    reason="Admin configured school workload rules",
                )
                db.commit()
                flash("School workload and substitution rules updated.", "success")

            return redirect(url_for("admin_timetable"))

        classes = db.execute("SELECT * FROM school_classes ORDER BY name").fetchall()
        subjects = db.execute("SELECT * FROM subjects ORDER BY code").fetchall()
        teachers = db.execute("SELECT id, full_name FROM users WHERE role = 'teacher' ORDER BY full_name").fetchall()
        slots = db.execute(
            """
            SELECT ts.*, sc.name AS class_name, s.code AS subject_code, s.name AS subject_name, u.full_name AS teacher_name
            FROM timetable_slots ts
            JOIN school_classes sc ON sc.id = ts.class_id
            JOIN subjects s ON s.id = ts.subject_id
            JOIN users u ON u.id = ts.teacher_id
            ORDER BY ts.day_of_week, ts.period_number, sc.name
            """
        ).fetchall()
        rules = db.execute("SELECT * FROM school_rules ORDER BY id LIMIT 1").fetchone()

        return render_template(
            "admin_timetable.html",
            classes=classes,
            subjects=subjects,
            teachers=teachers,
            slots=slots,
            rules=rules,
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
