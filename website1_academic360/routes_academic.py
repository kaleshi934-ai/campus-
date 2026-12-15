"""Blueprint for attendance, internal marks, student profile, and admin rule configuration."""

from datetime import date
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from academic_logic import calculate_subject_attendance, calculate_subject_marks
from auth import get_current_user, roles_required
from database.db import get_db, log_audit

academic_bp = Blueprint("academic", __name__)


def _get_student_profile_and_subjects(db, student_id: int):
    """Fetch student's profile, scheme settings, and enrolled subjects."""
    profile = db.execute(
        """
        SELECT sp.register_number, sp.current_semester,
               b.name AS batch_name, b.branch,
               s.id AS scheme_id, s.code AS scheme_code, s.name AS scheme_name,
               s.description AS scheme_description,
               s.min_attendance_percent, s.required_activity_points,
               adv.full_name AS advisor_name, adv.email AS advisor_email
        FROM student_profiles sp
        JOIN batches b ON b.id = sp.batch_id
        JOIN schemes s ON s.id = b.scheme_id
        LEFT JOIN users adv ON adv.id = sp.advisor_id
        WHERE sp.user_id = ?
        """,
        (student_id,),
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
        (student_id,),
    ).fetchall()
    return profile, subjects


def _get_faculty_subject_or_403(db, subject_id: int, faculty_id: int):
    """Return subject row only if assigned to the current faculty member."""
    subject = db.execute(
        """
        SELECT sub.*, s.code AS scheme_code, s.name AS scheme_name, s.min_attendance_percent
        FROM subjects sub
        JOIN schemes s ON s.id = sub.scheme_id
        WHERE sub.id = ?
        """,
        (subject_id,),
    ).fetchone()
    if subject is None:
        abort(404)
    if subject["faculty_id"] != faculty_id:
        abort(403)
    return subject


# ----------------------------------------------------------------------
# Student Views
# ----------------------------------------------------------------------
@academic_bp.route("/student/profile")
@roles_required("student")
def student_profile():
    user = get_current_user()
    db = get_db()
    profile, subjects = _get_student_profile_and_subjects(db, user["id"])
    available_subjects = []
    if profile:
        available_subjects = db.execute(
            """
            SELECT id, code, name, semester
            FROM subjects
            WHERE scheme_id = ?
              AND id NOT IN (SELECT subject_id FROM enrollments WHERE student_id = ?)
            ORDER BY semester, code
            """,
            (profile["scheme_id"], user["id"]),
        ).fetchall()
    return render_template(
        "student_profile.html",
        profile=profile,
        subjects=subjects,
        available_subjects=available_subjects,
    )


@academic_bp.route("/student/attendance")
@roles_required("student")
def student_attendance():
    user = get_current_user()
    db = get_db()
    profile, subjects = _get_student_profile_and_subjects(db, user["id"])
    min_req = float(profile["min_attendance_percent"]) if profile else 75.0

    subject_attendance = []
    for sub in subjects:
        summary = calculate_subject_attendance(
            db, user["id"], sub["id"], sub["scheme_id"], min_required_percent=min_req
        )
        sessions = db.execute(
            """
            SELECT ar.class_date, ar.hours_conducted, ar.hours_attended, u.full_name AS recorded_by_name
            FROM attendance_records ar
            JOIN users u ON u.id = ar.recorded_by
            WHERE ar.student_id = ? AND ar.subject_id = ?
            ORDER BY ar.class_date DESC, ar.id DESC
            LIMIT 15
            """,
            (user["id"], sub["id"]),
        ).fetchall()
        subject_attendance.append({"subject": sub, "summary": summary, "sessions": sessions})

    return render_template(
        "student_attendance.html",
        profile=profile,
        subject_attendance=subject_attendance,
    )


@academic_bp.route("/student/marks")
@roles_required("student")
def student_marks():
    user = get_current_user()
    db = get_db()
    profile, subjects = _get_student_profile_and_subjects(db, user["id"])

    subject_marks = []
    for sub in subjects:
        breakdown = calculate_subject_marks(db, user["id"], sub["id"], include_unpublished=False)
        subject_marks.append({"subject": sub, "breakdown": breakdown})

    return render_template(
        "student_marks.html",
        profile=profile,
        subject_marks=subject_marks,
    )


# ----------------------------------------------------------------------
# Faculty Attendance Management
# ----------------------------------------------------------------------
@academic_bp.route("/faculty/attendance")
@roles_required("faculty")
def faculty_attendance_index():
    user = get_current_user()
    db = get_db()
    subjects = db.execute(
        """
        SELECT sub.id, sub.code, sub.name, sub.semester, s.code AS scheme_code
        FROM subjects sub
        JOIN schemes s ON s.id = sub.scheme_id
        WHERE sub.faculty_id = ?
        ORDER BY sub.code
        """,
        (user["id"],),
    ).fetchall()
    if len(subjects) == 1:
        return redirect(url_for("academic.faculty_subject_attendance", subject_id=subjects[0]["id"]))
    return render_template("faculty_attendance.html", subjects=subjects, active_subject=None)


@academic_bp.route("/faculty/subject/<int:subject_id>/attendance", methods=["GET", "POST"])
@roles_required("faculty")
def faculty_subject_attendance(subject_id: int):
    user = get_current_user()
    db = get_db()
    active_subject = _get_faculty_subject_or_403(db, subject_id, user["id"])

    subjects = db.execute(
        "SELECT id, code, name, semester FROM subjects WHERE faculty_id = ? ORDER BY code",
        (user["id"],),
    ).fetchall()

    enrolled_students = db.execute(
        """
        SELECT u.id, u.username, u.full_name, sp.register_number
        FROM enrollments e
        JOIN users u ON u.id = e.student_id
        LEFT JOIN student_profiles sp ON sp.user_id = u.id
        WHERE e.subject_id = ?
        ORDER BY sp.register_number, u.username
        """,
        (subject_id,),
    ).fetchall()

    if request.method == "POST":
        class_date = request.form.get("class_date", "").strip()
        try:
            hours_conducted = float(request.form.get("hours_conducted", "1"))
        except ValueError:
            flash("Hours conducted must be a valid number.", "danger")
            return redirect(url_for("academic.faculty_subject_attendance", subject_id=subject_id))

        if not class_date or hours_conducted <= 0 or hours_conducted > 12:
            flash("Provide a valid class date and hours conducted (between 0.5 and 12).", "danger")
            return redirect(url_for("academic.faculty_subject_attendance", subject_id=subject_id))

        saved_count = 0
        for student in enrolled_students:
            raw_att = request.form.get(f"attended_{student['id']}", "").strip()
            if raw_att == "":
                continue
            try:
                hours_attended = float(raw_att)
            except ValueError:
                flash(f"Invalid attended hours for {student['full_name']}.", "danger")
                return redirect(url_for("academic.faculty_subject_attendance", subject_id=subject_id))

            if hours_attended < 0 or hours_attended > hours_conducted:
                flash(
                    f"Attended hours for {student['full_name']} must be between 0 and {hours_conducted}.",
                    "danger",
                )
                return redirect(url_for("academic.faculty_subject_attendance", subject_id=subject_id))

            cur = db.execute(
                """
                INSERT INTO attendance_records (student_id, subject_id, class_date, hours_conducted, hours_attended, recorded_by)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (student["id"], subject_id, class_date, hours_conducted, hours_attended, user["id"]),
            )
            log_audit(
                db,
                actor_id=user["id"],
                entity_type="attendance",
                entity_id=cur.lastrowid,
                action="record_class_attendance",
                new_value=f"{student['username']} | {active_subject['code']} | {class_date}: {hours_attended}/{hours_conducted} hrs",
                reason="Faculty attendance entry",
            )
            saved_count += 1

        db.commit()
        flash(f"Saved attendance for {saved_count} student(s) on {class_date}.", "success")
        return redirect(url_for("academic.faculty_subject_attendance", subject_id=subject_id))

    student_summaries = []
    for student in enrolled_students:
        summary = calculate_subject_attendance(
            db,
            student["id"],
            subject_id,
            active_subject["scheme_id"],
            min_required_percent=float(active_subject["min_attendance_percent"]),
        )
        student_summaries.append({"student": student, "summary": summary})

    recent_sessions = db.execute(
        """
        SELECT ar.id, ar.class_date, ar.hours_conducted, ar.hours_attended,
               u.full_name AS student_name, u.username
        FROM attendance_records ar
        JOIN users u ON u.id = ar.student_id
        WHERE ar.subject_id = ?
        ORDER BY ar.class_date DESC, ar.id DESC
        LIMIT 20
        """,
        (subject_id,),
    ).fetchall()

    return render_template(
        "faculty_attendance.html",
        subjects=subjects,
        active_subject=active_subject,
        student_summaries=student_summaries,
        recent_sessions=recent_sessions,
        today_str=date.today().isoformat(),
    )


# ----------------------------------------------------------------------
# Faculty Internal Marks Entry & Publication
# ----------------------------------------------------------------------
@academic_bp.route("/faculty/marks")
@roles_required("faculty")
def faculty_marks_index():
    user = get_current_user()
    db = get_db()
    subjects = db.execute(
        "SELECT id, code, name, semester FROM subjects WHERE faculty_id = ? ORDER BY code",
        (user["id"],),
    ).fetchall()
    if len(subjects) == 1:
        return redirect(url_for("academic.faculty_subject_marks", subject_id=subjects[0]["id"]))
    return render_template("faculty_marks.html", subjects=subjects, active_subject=None)


@academic_bp.route("/faculty/subject/<int:subject_id>/marks", methods=["GET", "POST"])
@roles_required("faculty")
def faculty_subject_marks(subject_id: int):
    user = get_current_user()
    db = get_db()
    active_subject = _get_faculty_subject_or_403(db, subject_id, user["id"])

    subjects = db.execute(
        "SELECT id, code, name, semester FROM subjects WHERE faculty_id = ? ORDER BY code",
        (user["id"],),
    ).fetchall()

    components = db.execute(
        """
        SELECT * FROM assessment_components
        WHERE subject_id = ?
        ORDER BY is_attendance_component ASC, id ASC
        """,
        (subject_id,),
    ).fetchall()

    enrolled_students = db.execute(
        """
        SELECT u.id, u.username, u.full_name, sp.register_number
        FROM enrollments e
        JOIN users u ON u.id = e.student_id
        LEFT JOIN student_profiles sp ON sp.user_id = u.id
        WHERE e.subject_id = ?
        ORDER BY sp.register_number, u.username
        """,
        (subject_id,),
    ).fetchall()

    if request.method == "POST":
        action = request.form.get("action", "save_marks")

        if action == "sync_attendance_marks":
            att_comp = db.execute(
                "SELECT * FROM assessment_components WHERE subject_id = ? AND is_attendance_component = 1 LIMIT 1",
                (subject_id,),
            ).fetchone()
            if att_comp is None:
                flash("No attendance assessment component is configured for this subject.", "warning")
                return redirect(url_for("academic.faculty_subject_marks", subject_id=subject_id))

            publish_flag = 1 if request.form.get("publish_attendance") == "1" else 0
            updated = 0
            for student in enrolled_students:
                att_summary = calculate_subject_attendance(
                    db, student["id"], subject_id, active_subject["scheme_id"],
                    min_required_percent=float(active_subject["min_attendance_percent"]),
                )
                if att_summary["hours_conducted"] <= 0:
                    continue

                marks_val = min(float(att_summary["attendance_marks"]), float(att_comp["max_marks"]))
                existing = db.execute(
                    "SELECT id, marks_obtained, is_published FROM student_marks WHERE student_id = ? AND component_id = ?",
                    (student["id"], att_comp["id"]),
                ).fetchone()

                if existing:
                    old_desc = f"{existing['marks_obtained']} (pub={existing['is_published']})"
                    db.execute(
                        """
                        UPDATE student_marks
                        SET marks_obtained = ?, is_published = ?, entered_by = ?, updated_at = CURRENT_TIMESTAMP
                        WHERE id = ?
                        """,
                        (marks_val, publish_flag, user["id"], existing["id"]),
                    )
                    entity_id = existing["id"]
                else:
                    old_desc = "none"
                    cur = db.execute(
                        """
                        INSERT INTO student_marks (student_id, component_id, marks_obtained, is_published, entered_by)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (student["id"], att_comp["id"], marks_val, publish_flag, user["id"]),
                    )
                    entity_id = cur.lastrowid

                log_audit(
                    db,
                    actor_id=user["id"],
                    entity_type="marks",
                    entity_id=entity_id,
                    action="sync_attendance_marks",
                    old_value=old_desc,
                    new_value=f"{marks_val} (pub={publish_flag})",
                    reason=att_summary["rule_used"],
                )
                updated += 1

            db.commit()
            flash(f"Synced calculated attendance marks for {updated} student(s).", "success")
            return redirect(url_for("academic.faculty_subject_marks", subject_id=subject_id))

        # Standard component marks entry + publication
        component_id_raw = request.form.get("component_id", "")
        if not component_id_raw.isdigit():
            flash("Please choose a valid assessment component.", "danger")
            return redirect(url_for("academic.faculty_subject_marks", subject_id=subject_id))

        comp = db.execute(
            "SELECT * FROM assessment_components WHERE id = ? AND subject_id = ?",
            (int(component_id_raw), subject_id),
        ).fetchone()
        if comp is None:
            abort(404)

        publish_flag = 1 if request.form.get("is_published") == "1" else 0
        reason = request.form.get("reason", "").strip() or "Faculty marks entry/update"

        saved_count = 0
        for student in enrolled_students:
            raw_val = request.form.get(f"marks_{student['id']}", "").strip()
            if raw_val == "":
                continue
            try:
                val = float(raw_val)
            except ValueError:
                flash(f"Marks for {student['full_name']} must be numeric.", "danger")
                return redirect(url_for("academic.faculty_subject_marks", subject_id=subject_id))

            if val < 0 or val > float(comp["max_marks"]):
                flash(
                    f"Marks for {student['full_name']} must be between 0 and {comp['max_marks']}.",
                    "danger",
                )
                return redirect(url_for("academic.faculty_subject_marks", subject_id=subject_id))

            existing = db.execute(
                "SELECT id, marks_obtained, is_published FROM student_marks WHERE student_id = ? AND component_id = ?",
                (student["id"], comp["id"]),
            ).fetchone()

            if existing:
                old_desc = f"{existing['marks_obtained']} (pub={existing['is_published']})"
                db.execute(
                    """
                    UPDATE student_marks
                    SET marks_obtained = ?, is_published = ?, entered_by = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (val, publish_flag, user["id"], existing["id"]),
                )
                entity_id = existing["id"]
            else:
                old_desc = "none"
                cur = db.execute(
                    """
                    INSERT INTO student_marks (student_id, component_id, marks_obtained, is_published, entered_by)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (student["id"], comp["id"], val, publish_flag, user["id"]),
                )
                entity_id = cur.lastrowid

            log_audit(
                db,
                actor_id=user["id"],
                entity_type="marks",
                entity_id=entity_id,
                action="update_marks",
                old_value=old_desc,
                new_value=f"{student['username']} | {comp['name']}: {val} (pub={publish_flag})",
                reason=reason,
            )
            saved_count += 1

        db.commit()
        status_label = "published" if publish_flag else "saved as draft"
        flash(f"{comp['name']} marks {status_label} for {saved_count} student(s).", "success")
        return redirect(url_for("academic.faculty_subject_marks", subject_id=subject_id))

    student_mark_rows = []
    for student in enrolled_students:
        breakdown = calculate_subject_marks(db, student["id"], subject_id, include_unpublished=True)
        att_summary = calculate_subject_attendance(
            db, student["id"], subject_id, active_subject["scheme_id"],
            min_required_percent=float(active_subject["min_attendance_percent"]),
        )
        student_mark_rows.append(
            {
                "student": student,
                "breakdown": breakdown,
                "att_summary": att_summary,
            }
        )

    return render_template(
        "faculty_marks.html",
        subjects=subjects,
        active_subject=active_subject,
        components=components,
        student_mark_rows=student_mark_rows,
    )


# ----------------------------------------------------------------------
# Admin Configurable Rules & Enrollments
# ----------------------------------------------------------------------
@academic_bp.route("/admin/rules", methods=["GET", "POST"])
@roles_required("admin")
def admin_rules():
    db = get_db()
    admin_user = get_current_user()

    if request.method == "POST":
        action = request.form.get("action", "")

        if action == "add_attendance_rule":
            scheme_id = request.form.get("scheme_id", "").strip()
            subject_id = request.form.get("subject_id", "").strip()
            try:
                min_p = float(request.form.get("min_percent", "0"))
                max_p = float(request.form.get("max_percent", "100"))
                marks = float(request.form.get("marks_awarded", "0"))
            except ValueError:
                flash("Percentages and marks must be numeric.", "danger")
                return redirect(url_for("academic.admin_rules"))

            if not scheme_id.isdigit() or min_p < 0 or max_p > 100 or min_p > max_p or marks < 0:
                flash("Provide valid percentage bounds (0–100) and marks.", "danger")
                return redirect(url_for("academic.admin_rules"))

            sub_val = int(subject_id) if subject_id.isdigit() else None
            cur = db.execute(
                """
                INSERT INTO attendance_mark_rules (scheme_id, subject_id, min_percent, max_percent, marks_awarded)
                VALUES (?, ?, ?, ?, ?)
                """,
                (int(scheme_id), sub_val, min_p, max_p, marks),
            )
            log_audit(
                db,
                admin_user["id"],
                "attendance_rule",
                cur.lastrowid,
                "create",
                new_value=f"{min_p}%-{max_p}% -> {marks} marks",
            )
            db.commit()
            flash("Attendance mark rule added.", "success")

        elif action == "add_component":
            subject_id = request.form.get("subject_id", "").strip()
            name = request.form.get("name", "").strip()
            is_att = 1 if request.form.get("is_attendance_component") == "1" else 0
            try:
                max_marks = float(request.form.get("max_marks", "10"))
                weightage = float(request.form.get("weightage", "1"))
            except ValueError:
                flash("Max marks and weightage must be numbers.", "danger")
                return redirect(url_for("academic.admin_rules"))

            if not subject_id.isdigit() or not name or max_marks <= 0 or weightage <= 0:
                flash("Provide valid component name, max marks, and weightage.", "danger")
                return redirect(url_for("academic.admin_rules"))

            dup = db.execute(
                "SELECT id FROM assessment_components WHERE subject_id = ? AND name = ?",
                (int(subject_id), name),
            ).fetchone()
            if dup:
                flash("That component name already exists for the selected subject.", "danger")
                return redirect(url_for("academic.admin_rules"))

            cur = db.execute(
                """
                INSERT INTO assessment_components (subject_id, name, max_marks, weightage, is_attendance_component)
                VALUES (?, ?, ?, ?, ?)
                """,
                (int(subject_id), name, max_marks, weightage, is_att),
            )
            log_audit(
                db,
                admin_user["id"],
                "assessment_component",
                cur.lastrowid,
                "create",
                new_value=f"subject={subject_id}, {name} (max={max_marks}, w={weightage})",
            )
            db.commit()
            flash(f"Assessment component '{name}' added.", "success")

        elif action == "enroll_student":
            student_id = request.form.get("student_id", "").strip()
            subject_id = request.form.get("subject_id", "").strip()
            if not student_id.isdigit() or not subject_id.isdigit():
                flash("Select both a student and a subject.", "danger")
                return redirect(url_for("academic.admin_rules"))

            dup = db.execute(
                "SELECT id FROM enrollments WHERE student_id = ? AND subject_id = ?",
                (int(student_id), int(subject_id)),
            ).fetchone()
            if dup:
                flash("Student is already enrolled in that subject.", "warning")
                return redirect(url_for("academic.admin_rules"))

            cur = db.execute(
                "INSERT INTO enrollments (student_id, subject_id) VALUES (?, ?)",
                (int(student_id), int(subject_id)),
            )
            log_audit(
                db,
                admin_user["id"],
                "enrollment",
                cur.lastrowid,
                "enroll",
                new_value=f"student={student_id}, subject={subject_id}",
            )
            db.commit()
            flash("Student enrolled in subject.", "success")

        return redirect(url_for("academic.admin_rules"))

    schemes = db.execute("SELECT * FROM schemes ORDER BY id DESC").fetchall()
    subjects = db.execute(
        """
        SELECT sub.*, s.code AS scheme_code
        FROM subjects sub JOIN schemes s ON s.id = sub.scheme_id
        ORDER BY sub.code
        """
    ).fetchall()
    rules = db.execute(
        """
        SELECT r.*, s.code AS scheme_code, sub.code AS subject_code
        FROM attendance_mark_rules r
        JOIN schemes s ON s.id = r.scheme_id
        LEFT JOIN subjects sub ON sub.id = r.subject_id
        ORDER BY s.code, r.subject_id, r.min_percent DESC
        """
    ).fetchall()
    components = db.execute(
        """
        SELECT ac.*, sub.code AS subject_code, sub.name AS subject_name
        FROM assessment_components ac
        JOIN subjects sub ON sub.id = ac.subject_id
        ORDER BY sub.code, ac.id
        """
    ).fetchall()
    students = db.execute(
        """
        SELECT u.id, u.username, u.full_name, sp.register_number
        FROM users u
        LEFT JOIN student_profiles sp ON sp.user_id = u.id
        WHERE u.role = 'student'
        ORDER BY u.username
        """
    ).fetchall()
    enrollments = db.execute(
        """
        SELECT e.id, u.username, u.full_name, sub.code AS subject_code, sub.name AS subject_name
        FROM enrollments e
        JOIN users u ON u.id = e.student_id
        JOIN subjects sub ON sub.id = e.subject_id
        ORDER BY u.username, sub.code
        """
    ).fetchall()

    return render_template(
        "admin_rules.html",
        schemes=schemes,
        subjects=subjects,
        rules=rules,
        components=components,
        students=students,
        enrollments=enrollments,
    )
