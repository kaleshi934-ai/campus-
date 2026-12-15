"""Blueprint for student self-enrollment, correction requests, activity-point uploads, and reports."""

from pathlib import Path
import uuid
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from werkzeug.utils import secure_filename

from academic_logic import calculate_subject_attendance, calculate_subject_marks
from auth import get_current_user, login_required, roles_required
from database.db import get_db, log_audit

workflows_bp = Blueprint("workflows", __name__)

ALLOWED_CERT_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg"}


def _has_valid_magic_bytes(file_storage, ext: str) -> bool:
    """Verify file header matches its extension so disguised executables/scripts are blocked."""
    header = file_storage.stream.read(16)
    file_storage.stream.seek(0)
    if ext == ".pdf":
        return header.startswith(b"%PDF-")
    if ext == ".png":
        return header.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in {".jpg", ".jpeg"}:
        return header.startswith(b"\xff\xd8\xff")
    return False


# ----------------------------------------------------------------------
# Student Self-Enrollment (for available subjects in their scheme)
# ----------------------------------------------------------------------
@workflows_bp.route("/student/enroll", methods=["POST"])
@roles_required("student")
def student_enroll():
    user = get_current_user()
    db = get_db()

    profile = db.execute(
        """
        SELECT b.scheme_id
        FROM student_profiles sp
        JOIN batches b ON b.id = sp.batch_id
        WHERE sp.user_id = ?
        """,
        (user["id"],),
    ).fetchone()
    if profile is None:
        flash("Student profile not found.", "danger")
        return redirect(url_for("academic.student_profile"))

    action = request.form.get("action", "enroll_one")

    if action == "enroll_all":
        available = db.execute(
            """
            SELECT id FROM subjects
            WHERE scheme_id = ?
              AND id NOT IN (SELECT subject_id FROM enrollments WHERE student_id = ?)
            """,
            (profile["scheme_id"], user["id"]),
        ).fetchall()
        for row in available:
            cur = db.execute(
                "INSERT INTO enrollments (student_id, subject_id) VALUES (?, ?)",
                (user["id"], row["id"]),
            )
            log_audit(
                db, user["id"], "enrollment", cur.lastrowid, "student_self_enroll",
                new_value=f"subject_id={row['id']}", reason="Student enrolled in scheme subjects",
            )
        db.commit()
        flash(f"Enrolled in {len(available)} subject(s).", "success")
        return redirect(url_for("academic.student_profile"))

    subject_id_raw = request.form.get("subject_id", "").strip()
    if not subject_id_raw.isdigit():
        flash("Select a valid subject to enroll.", "danger")
        return redirect(url_for("academic.student_profile"))

    subject = db.execute(
        "SELECT id, code, name, scheme_id FROM subjects WHERE id = ? AND scheme_id = ?",
        (int(subject_id_raw), profile["scheme_id"]),
    ).fetchone()
    if subject is None:
        flash("Subject is not available under your scheme.", "danger")
        return redirect(url_for("academic.student_profile"))

    existing = db.execute(
        "SELECT id FROM enrollments WHERE student_id = ? AND subject_id = ?",
        (user["id"], subject["id"]),
    ).fetchone()
    if existing:
        flash(f"Already enrolled in {subject['code']}.", "info")
        return redirect(url_for("academic.student_profile"))

    cur = db.execute(
        "INSERT INTO enrollments (student_id, subject_id) VALUES (?, ?)",
        (user["id"], subject["id"]),
    )
    log_audit(
        db, user["id"], "enrollment", cur.lastrowid, "student_self_enroll",
        new_value=f"{subject['code']} - {subject['name']}", reason="Student self-enrollment",
    )
    db.commit()
    flash(f"Enrolled in {subject['code']} — {subject['name']}.", "success")
    return redirect(url_for("academic.student_profile"))


# ----------------------------------------------------------------------
# Student Correction Requests
# ----------------------------------------------------------------------
@workflows_bp.route("/student/corrections", methods=["GET", "POST"])
@roles_required("student")
def student_corrections():
    user = get_current_user()
    db = get_db()

    subjects = db.execute(
        """
        SELECT sub.id, sub.code, sub.name
        FROM enrollments e
        JOIN subjects sub ON sub.id = e.subject_id
        WHERE e.student_id = ?
        ORDER BY sub.code
        """,
        (user["id"],),
    ).fetchall()

    components = db.execute(
        """
        SELECT ac.id, ac.name, ac.subject_id, sub.code AS subject_code
        FROM assessment_components ac
        JOIN subjects sub ON sub.id = ac.subject_id
        JOIN enrollments e ON e.subject_id = sub.id
        WHERE e.student_id = ?
        ORDER BY sub.code, ac.id
        """,
        (user["id"],),
    ).fetchall()

    if request.method == "POST":
        subject_id_raw = request.form.get("subject_id", "").strip()
        record_type = request.form.get("record_type", "").strip()
        component_id_raw = request.form.get("component_id", "").strip()
        current_val = request.form.get("current_reported_value", "").strip()
        requested_val = request.form.get("requested_value", "").strip()
        reason = request.form.get("reason", "").strip()

        if (
            not subject_id_raw.isdigit()
            or record_type not in {"marks", "attendance"}
            or not current_val
            or not requested_val
            or len(reason) < 5
        ):
            flash("Please complete all fields (reason must be at least 5 characters).", "danger")
            return redirect(url_for("workflows.student_corrections"))

        enrolled = db.execute(
            "SELECT 1 FROM enrollments WHERE student_id = ? AND subject_id = ?",
            (user["id"], int(subject_id_raw)),
        ).fetchone()
        if enrolled is None:
            abort(403)

        comp_val = int(component_id_raw) if (record_type == "marks" and component_id_raw.isdigit()) else None
        if comp_val is not None:
            comp_match = db.execute(
                "SELECT id FROM assessment_components WHERE id = ? AND subject_id = ?",
                (comp_val, int(subject_id_raw)),
            ).fetchone()
            if comp_match is None:
                comp_val = None

        cur = db.execute(
            """
            INSERT INTO correction_requests (
                student_id, subject_id, record_type, component_id,
                current_reported_value, requested_value, reason, status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')
            """,
            (user["id"], int(subject_id_raw), record_type, comp_val, current_val, requested_val, reason),
        )
        log_audit(
            db,
            actor_id=user["id"],
            entity_type="correction_request",
            entity_id=cur.lastrowid,
            action="submit_correction_request",
            old_value=current_val,
            new_value=requested_val,
            reason=reason,
        )
        db.commit()
        flash("Correction request submitted for faculty review. (Supports official college procedure.)", "success")
        return redirect(url_for("workflows.student_corrections"))

    requests_list = db.execute(
        """
        SELECT cr.*, sub.code AS subject_code, sub.name AS subject_name,
               ac.name AS component_name, rev.full_name AS reviewer_name
        FROM correction_requests cr
        JOIN subjects sub ON sub.id = cr.subject_id
        LEFT JOIN assessment_components ac ON ac.id = cr.component_id
        LEFT JOIN users rev ON rev.id = cr.reviewed_by
        WHERE cr.student_id = ?
        ORDER BY cr.id DESC
        """,
        (user["id"],),
    ).fetchall()

    change_history = db.execute(
        """
        SELECT al.created_at, al.action, al.old_value, al.new_value, al.reason, u.full_name AS editor_name
        FROM audit_logs al
        JOIN users u ON u.id = al.actor_id
        WHERE al.entity_type = 'correction_request'
          AND al.entity_id IN (SELECT id FROM correction_requests WHERE student_id = ?)
        ORDER BY al.id DESC
        LIMIT 25
        """,
        (user["id"],),
    ).fetchall()

    return render_template(
        "student_corrections.html",
        subjects=subjects,
        components=components,
        requests_list=requests_list,
        change_history=change_history,
    )


# ----------------------------------------------------------------------
# Faculty Correction Review
# ----------------------------------------------------------------------
@workflows_bp.route("/faculty/corrections", methods=["GET", "POST"])
@roles_required("faculty")
def faculty_corrections():
    user = get_current_user()
    db = get_db()

    if request.method == "POST":
        req_id_raw = request.form.get("request_id", "").strip()
        new_status = request.form.get("status", "").strip()
        remarks = request.form.get("faculty_remarks", "").strip()

        if not req_id_raw.isdigit() or new_status not in {"approved", "rejected", "clarification_requested"}:
            flash("Invalid correction review action.", "danger")
            return redirect(url_for("workflows.faculty_corrections"))

        corr = db.execute(
            """
            SELECT cr.*, sub.faculty_id
            FROM correction_requests cr
            JOIN subjects sub ON sub.id = cr.subject_id
            WHERE cr.id = ?
            """,
            (int(req_id_raw),),
        ).fetchone()
        if corr is None:
            abort(404)
        if corr["faculty_id"] != user["id"]:
            abort(403)

        old_status = corr["status"]
        db.execute(
            """
            UPDATE correction_requests
            SET status = ?, faculty_remarks = ?, reviewed_by = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (new_status, remarks, user["id"], corr["id"]),
        )
        log_audit(
            db,
            actor_id=user["id"],
            entity_type="correction_request",
            entity_id=corr["id"],
            action=f"review_{new_status}",
            old_value=f"status={old_status} ({corr['current_reported_value']})",
            new_value=f"status={new_status} (requested={corr['requested_value']})",
            reason=remarks or f"Reviewed by {user['full_name']}",
        )
        db.commit()
        flash(f"Correction request #{corr['id']} marked as {new_status.replace('_', ' ')}.", "success")
        return redirect(url_for("workflows.faculty_corrections"))

    requests_list = db.execute(
        """
        SELECT cr.*, sub.code AS subject_code, sub.name AS subject_name,
               ac.name AS component_name, stu.full_name AS student_name, stu.username AS student_username
        FROM correction_requests cr
        JOIN subjects sub ON sub.id = cr.subject_id
        JOIN users stu ON stu.id = cr.student_id
        LEFT JOIN assessment_components ac ON ac.id = cr.component_id
        WHERE sub.faculty_id = ?
        ORDER BY CASE WHEN cr.status IN ('pending', 'clarification_requested') THEN 0 ELSE 1 END, cr.id DESC
        """,
        (user["id"],),
    ).fetchall()

    return render_template("faculty_corrections.html", requests_list=requests_list)


# ----------------------------------------------------------------------
# Student Activity Points & Certificate Upload
# ----------------------------------------------------------------------
@workflows_bp.route("/student/activities", methods=["GET", "POST"])
@roles_required("student")
def student_activities():
    user = get_current_user()
    db = get_db()

    profile = db.execute(
        """
        SELECT b.scheme_id, s.code AS scheme_code, s.required_activity_points
        FROM student_profiles sp
        JOIN batches b ON b.id = sp.batch_id
        JOIN schemes s ON s.id = b.scheme_id
        WHERE sp.user_id = ?
        """,
        (user["id"],),
    ).fetchone()

    scheme_id = profile["scheme_id"] if profile else 1
    required_points = int(profile["required_activity_points"]) if profile else 100

    categories = db.execute(
        "SELECT * FROM activity_categories WHERE scheme_id = ? ORDER BY group_code",
        (scheme_id,),
    ).fetchall()

    if request.method == "POST":
        category_id_raw = request.form.get("category_id", "").strip()
        title = request.form.get("title", "").strip()
        activity_date = request.form.get("activity_date", "").strip()
        claimed_raw = request.form.get("claimed_points", "").strip()
        cert_file = request.files.get("certificate")

        if not category_id_raw.isdigit() or len(title) < 3 or not activity_date:
            flash("Please fill in activity group, title, and date.", "danger")
            return redirect(url_for("workflows.student_activities"))

        cat = db.execute(
            "SELECT * FROM activity_categories WHERE id = ? AND scheme_id = ?",
            (int(category_id_raw), scheme_id),
        ).fetchone()
        if cat is None:
            flash("Invalid activity category selected.", "danger")
            return redirect(url_for("workflows.student_activities"))

        try:
            claimed_points = float(claimed_raw)
        except ValueError:
            flash("Claimed points must be a number.", "danger")
            return redirect(url_for("workflows.student_activities"))

        if claimed_points <= 0 or claimed_points > float(cat["max_group_points"]):
            flash(f"Claimed points must be between 1 and {cat['max_group_points']} for {cat['group_code']}.", "danger")
            return redirect(url_for("workflows.student_activities"))

        if cert_file is None or not cert_file.filename:
            flash("Please attach a certificate/evidence file (PDF, PNG, or JPG).", "danger")
            return redirect(url_for("workflows.student_activities"))

        original_name = secure_filename(cert_file.filename)
        ext = Path(original_name).suffix.lower()
        if ext not in ALLOWED_CERT_EXTENSIONS:
            flash("Only PDF, PNG, JPG, and JPEG certificate files are allowed.", "danger")
            return redirect(url_for("workflows.student_activities"))

        if not _has_valid_magic_bytes(cert_file, ext):
            flash("File contents do not match a valid PDF, PNG, or JPEG file.", "danger")
            return redirect(url_for("workflows.student_activities"))

        upload_dir = Path(current_app.config["UPLOAD_FOLDER"])
        upload_dir.mkdir(parents=True, exist_ok=True)
        stored_name = f"{uuid.uuid4().hex}{ext}"
        cert_file.save(upload_dir / stored_name)

        cur = db.execute(
            """
            INSERT INTO activity_submissions (
                student_id, category_id, title, activity_date, claimed_points,
                evidence_filename, original_filename, status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')
            """,
            (user["id"], cat["id"], title, activity_date, claimed_points, stored_name, original_name),
        )
        log_audit(
            db,
            actor_id=user["id"],
            entity_type="activity_submission",
            entity_id=cur.lastrowid,
            action="submit_activity_evidence",
            new_value=f"{title} ({claimed_points} pts, file={original_name})",
            reason="Submitted for advisor verification",
        )
        db.commit()
        flash("Activity certificate uploaded! Status is Pending until verified by your faculty advisor.", "success")
        return redirect(url_for("workflows.student_activities"))

    submissions = db.execute(
        """
        SELECT a.*, c.group_code, c.group_name, v.full_name AS verifier_name
        FROM activity_submissions a
        JOIN activity_categories c ON c.id = a.category_id
        LEFT JOIN users v ON v.id = a.verified_by
        WHERE a.student_id = ?
        ORDER BY a.id DESC
        """,
        (user["id"],),
    ).fetchall()

    approved_pts = 0.0
    pending_pts = 0.0
    rejected_pts = 0.0
    group_totals = {c["id"]: {"code": c["group_code"], "name": c["group_name"], "max": c["max_group_points"], "approved": 0.0, "pending": 0.0} for c in categories}

    for sub in submissions:
        if sub["status"] == "approved":
            pts = float(sub["approved_points"] if sub["approved_points"] is not None else sub["claimed_points"])
            approved_pts += pts
            if sub["category_id"] in group_totals:
                group_totals[sub["category_id"]]["approved"] += pts
        elif sub["status"] == "pending":
            pts = float(sub["claimed_points"])
            pending_pts += pts
            if sub["category_id"] in group_totals:
                group_totals[sub["category_id"]]["pending"] += pts
        elif sub["status"] == "rejected":
            rejected_pts += float(sub["claimed_points"])

    remaining_pts = max(0.0, required_points - approved_pts)

    return render_template(
        "student_activities.html",
        categories=categories,
        submissions=submissions,
        required_points=required_points,
        approved_pts=round(approved_pts, 1),
        pending_pts=round(pending_pts, 1),
        rejected_pts=round(rejected_pts, 1),
        remaining_pts=round(remaining_pts, 1),
        group_totals=list(group_totals.values()),
    )


# ----------------------------------------------------------------------
# Faculty Advisor Activity Verification
# ----------------------------------------------------------------------
@workflows_bp.route("/faculty/activities", methods=["GET", "POST"])
@roles_required("faculty")
def faculty_activities():
    user = get_current_user()
    if not user["is_advisor"]:
        abort(403)

    db = get_db()

    if request.method == "POST":
        sub_id_raw = request.form.get("submission_id", "").strip()
        decision = request.form.get("decision", "").strip()
        remarks = request.form.get("advisor_remarks", "").strip()
        approved_pts_raw = request.form.get("approved_points", "").strip()

        if not sub_id_raw.isdigit() or decision not in {"approved", "rejected"}:
            flash("Invalid verification request.", "danger")
            return redirect(url_for("workflows.faculty_activities"))

        sub = db.execute(
            """
            SELECT a.*, sp.advisor_id, c.max_group_points
            FROM activity_submissions a
            JOIN student_profiles sp ON sp.user_id = a.student_id
            JOIN activity_categories c ON c.id = a.category_id
            WHERE a.id = ?
            """,
            (int(sub_id_raw),),
        ).fetchone()
        if sub is None:
            abort(404)
        if sub["advisor_id"] != user["id"]:
            abort(403)

        if decision == "approved":
            try:
                pts = float(approved_pts_raw) if approved_pts_raw else float(sub["claimed_points"])
            except ValueError:
                flash("Approved points must be numeric.", "danger")
                return redirect(url_for("workflows.faculty_activities"))
            if pts < 0 or pts > float(sub["max_group_points"]):
                flash(f"Approved points must be between 0 and {sub['max_group_points']}.", "danger")
                return redirect(url_for("workflows.faculty_activities"))
        else:
            pts = 0.0

        old_status = sub["status"]
        db.execute(
            """
            UPDATE activity_submissions
            SET status = ?, approved_points = ?, advisor_remarks = ?, verified_by = ?, verified_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (decision, pts, remarks, user["id"], sub["id"]),
        )
        log_audit(
            db,
            actor_id=user["id"],
            entity_type="activity_submission",
            entity_id=sub["id"],
            action=f"advisor_{decision}",
            old_value=f"status={old_status}, claimed={sub['claimed_points']}",
            new_value=f"status={decision}, approved={pts}",
            reason=remarks or f"Verified by advisor {user['full_name']}",
        )
        db.commit()
        flash(f"Submission #{sub['id']} marked as {decision}.", "success")
        return redirect(url_for("workflows.faculty_activities"))

    submissions = db.execute(
        """
        SELECT a.*, c.group_code, c.group_name, c.max_group_points,
               stu.full_name AS student_name, sp.register_number
        FROM activity_submissions a
        JOIN activity_categories c ON c.id = a.category_id
        JOIN users stu ON stu.id = a.student_id
        JOIN student_profiles sp ON sp.user_id = stu.id
        WHERE sp.advisor_id = ?
        ORDER BY CASE WHEN a.status = 'pending' THEN 0 ELSE 1 END, a.id DESC
        """,
        (user["id"],),
    ).fetchall()

    return render_template("faculty_activities.html", submissions=submissions)


# ----------------------------------------------------------------------
# Protected Evidence Download (Never directly executable)
# ----------------------------------------------------------------------
@workflows_bp.route("/activity/evidence/<int:submission_id>")
@login_required
def download_evidence(submission_id: int):
    user = get_current_user()
    db = get_db()
    sub = db.execute(
        """
        SELECT a.*, sp.advisor_id
        FROM activity_submissions a
        LEFT JOIN student_profiles sp ON sp.user_id = a.student_id
        WHERE a.id = ?
        """,
        (submission_id,),
    ).fetchone()
    if sub is None:
        abort(404)

    allowed = (
        user["role"] == "admin"
        or sub["student_id"] == user["id"]
        or (user["role"] == "faculty" and user["is_advisor"] and sub["advisor_id"] == user["id"])
    )
    if not allowed:
        abort(403)

    upload_dir = Path(current_app.config["UPLOAD_FOLDER"])
    file_path = upload_dir / sub["evidence_filename"]
    if not file_path.exists():
        abort(404)

    return send_from_directory(
        upload_dir,
        sub["evidence_filename"],
        as_attachment=True,
        download_name=sub["original_filename"],
    )


# ----------------------------------------------------------------------
# Progress Reports & Full Audit History
# ----------------------------------------------------------------------
@workflows_bp.route("/reports")
@login_required
def reports():
    user = get_current_user()
    db = get_db()

    if user["role"] == "student":
        profile = db.execute(
            """
            SELECT sp.register_number, sp.current_semester, b.name AS batch_name, b.branch,
                   s.id AS scheme_id, s.code AS scheme_code, s.min_attendance_percent, s.required_activity_points
            FROM student_profiles sp
            JOIN batches b ON b.id = sp.batch_id
            JOIN schemes s ON s.id = b.scheme_id
            WHERE sp.user_id = ?
            """,
            (user["id"],),
        ).fetchone()
        subjects = db.execute(
            """
            SELECT sub.id, sub.code, sub.name, sub.scheme_id
            FROM enrollments e JOIN subjects sub ON sub.id = e.subject_id
            WHERE e.student_id = ? ORDER BY sub.code
            """,
            (user["id"],),
        ).fetchall()
        min_req = float(profile["min_attendance_percent"]) if profile else 75.0
        rows = []
        for sub in subjects:
            att = calculate_subject_attendance(db, user["id"], sub["id"], sub["scheme_id"], min_req)
            mks = calculate_subject_marks(db, user["id"], sub["id"], include_unpublished=False)
            rows.append({"subject": sub, "att": att, "mks": mks})

        act_pts = db.execute(
            """
            SELECT COALESCE(SUM(CASE WHEN status = 'approved' THEN COALESCE(approved_points, claimed_points) ELSE 0 END), 0) AS pts
            FROM activity_submissions WHERE student_id = ?
            """,
            (user["id"],),
        ).fetchone()["pts"]
        return render_template("reports.html", mode="student", profile=profile, rows=rows, act_pts=act_pts)

    if user["role"] == "faculty":
        subjects = db.execute(
            """
            SELECT sub.*, s.min_attendance_percent
            FROM subjects sub JOIN schemes s ON s.id = sub.scheme_id
            WHERE sub.faculty_id = ? ORDER BY sub.code
            """,
            (user["id"],),
        ).fetchall()
        faculty_rows = []
        for sub in subjects:
            students = db.execute(
                """
                SELECT u.id, u.username, u.full_name
                FROM enrollments e JOIN users u ON u.id = e.student_id
                WHERE e.subject_id = ? ORDER BY u.username
                """,
                (sub["id"],),
            ).fetchall()
            student_entries = []
            for st in students:
                att = calculate_subject_attendance(db, st["id"], sub["id"], sub["scheme_id"], float(sub["min_attendance_percent"]))
                mks = calculate_subject_marks(db, st["id"], sub["id"], include_unpublished=True)
                student_entries.append({"student": st, "att": att, "mks": mks})
            faculty_rows.append({"subject": sub, "students": student_entries})
        audit_rows = db.execute(
            """
            SELECT al.*, u.full_name AS actor_name
            FROM audit_logs al JOIN users u ON u.id = al.actor_id
            WHERE al.actor_id = ?
            ORDER BY al.id DESC LIMIT 30
            """,
            (user["id"],),
        ).fetchall()
        return render_template("reports.html", mode="faculty", faculty_rows=faculty_rows, audit_rows=audit_rows)

    # Admin full system report + audit history
    subject_stats = db.execute(
        """
        SELECT sub.code, sub.name, u.full_name AS faculty_name,
               (SELECT COUNT(*) FROM enrollments e WHERE e.subject_id = sub.id) AS enrolled_count
        FROM subjects sub LEFT JOIN users u ON u.id = sub.faculty_id
        ORDER BY sub.code
        """
    ).fetchall()
    audit_rows = db.execute(
        """
        SELECT al.*, u.full_name AS actor_name, u.username AS actor_username
        FROM audit_logs al JOIN users u ON u.id = al.actor_id
        ORDER BY al.id DESC LIMIT 50
        """
    ).fetchall()
    return render_template("reports.html", mode="admin", subject_stats=subject_stats, audit_rows=audit_rows)
