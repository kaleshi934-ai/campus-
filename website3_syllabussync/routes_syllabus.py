"""Blueprint for syllabus coverage, student revision checklist, notes upload/download, and reports."""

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

from auth import get_current_user, login_required, roles_required
from database.db import get_db, log_audit
from syllabus_logic import STATUS_LABELS, get_subject_progress

syllabus_bp = Blueprint("syllabus", __name__)

ALLOWED_NOTE_EXTENSIONS = {".pdf", ".ppt", ".pptx", ".txt"}


def _is_valid_note_content(file_storage, ext: str) -> bool:
    """Validate file magic bytes / content against its extension."""
    sample = file_storage.stream.read(512)
    file_storage.stream.seek(0)
    if ext == ".pdf":
        return sample.startswith(b"%PDF-")
    if ext == ".pptx":
        return sample.startswith(b"PK\x03\x04")
    if ext == ".ppt":
        return sample.startswith(b"\xd0\xcf\x11\xe0")
    if ext == ".txt":
        if b"\x00" in sample:
            return False
        try:
            sample.decode("utf-8")
            return True
        except UnicodeDecodeError:
            return False
    return False


def _user_can_access_subject(db, user, subject_id: int) -> bool:
    """Check if user is admin, assigned teacher, or enrolled student."""
    if user["role"] == "admin":
        return True
    if user["role"] == "teacher":
        row = db.execute(
            "SELECT 1 FROM subjects WHERE id = ? AND teacher_id = ?", (subject_id, user["id"])
        ).fetchone()
        return row is not None
    if user["role"] == "student":
        row = db.execute(
            "SELECT 1 FROM enrollments WHERE student_id = ? AND subject_id = ?",
            (user["id"], subject_id),
        ).fetchone()
        return row is not None
    return False


# ----------------------------------------------------------------------
# Student: Read-Only Coverage View & Separate Personal Revision Checklist
# ----------------------------------------------------------------------
@syllabus_bp.route("/student/subject/<int:subject_id>")
@roles_required("student")
def student_subject_view(subject_id: int):
    user = get_current_user()
    db = get_db()
    if not _user_can_access_subject(db, user, subject_id):
        abort(403)

    subject = db.execute(
        """
        SELECT sub.*, u.full_name AS teacher_name
        FROM subjects sub LEFT JOIN users u ON u.id = sub.teacher_id
        WHERE sub.id = ?
        """,
        (subject_id,),
    ).fetchone()
    if subject is None:
        abort(404)

    progress = get_subject_progress(db, subject_id, student_id=user["id"])
    return render_template("student_subject.html", subject=subject, progress=progress)


@syllabus_bp.route("/student/revision/<int:subject_id>", methods=["POST"])
@roles_required("student")
def student_update_revision(subject_id: int):
    user = get_current_user()
    db = get_db()
    if not _user_can_access_subject(db, user, subject_id):
        abort(403)

    topic_id_raw = request.form.get("topic_id", "").strip()
    is_revised = 1 if request.form.get("is_revised") == "1" else 0
    personal_note = request.form.get("personal_note", "").strip()

    if not topic_id_raw.isdigit():
        flash("Invalid topic selected.", "danger")
        return redirect(url_for("syllabus.student_subject_view", subject_id=subject_id))

    topic_ok = db.execute(
        """
        SELECT t.id
        FROM topics t
        JOIN modules m ON m.id = t.module_id
        JOIN syllabus_versions sv ON sv.id = m.version_id
        WHERE t.id = ? AND sv.subject_id = ?
        """,
        (int(topic_id_raw), subject_id),
    ).fetchone()
    if topic_ok is None:
        abort(404)

    existing = db.execute(
        "SELECT id FROM student_revision_progress WHERE student_id = ? AND topic_id = ?",
        (user["id"], int(topic_id_raw)),
    ).fetchone()
    if existing:
        db.execute(
            """
            UPDATE student_revision_progress
            SET is_revised = ?, personal_note = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (is_revised, personal_note, existing["id"]),
        )
    else:
        db.execute(
            """
            INSERT INTO student_revision_progress (student_id, topic_id, is_revised, personal_note)
            VALUES (?, ?, ?, ?)
            """,
            (user["id"], int(topic_id_raw), is_revised, personal_note),
        )
    db.commit()
    flash("Personal revision checklist updated.", "success")
    return redirect(url_for("syllabus.student_subject_view", subject_id=subject_id))


# ----------------------------------------------------------------------
# Teacher: Update Topic Coverage & Upload / Manage Topic Notes
# ----------------------------------------------------------------------
@syllabus_bp.route("/teacher/subject/<int:subject_id>", methods=["GET", "POST"])
@roles_required("teacher")
def teacher_subject_manage(subject_id: int):
    user = get_current_user()
    db = get_db()
    subject = db.execute("SELECT * FROM subjects WHERE id = ?", (subject_id,)).fetchone()
    if subject is None:
        abort(404)
    if subject["teacher_id"] != user["id"]:
        abort(403)

    if request.method == "POST":
        action = request.form.get("action", "")

        if action == "update_coverage":
            topic_id_raw = request.form.get("topic_id", "").strip()
            new_status = request.form.get("status", "").strip()
            teaching_date = request.form.get("teaching_date", "").strip()
            remarks = request.form.get("remarks", "").strip()

            if not topic_id_raw.isdigit() or new_status not in STATUS_LABELS:
                flash("Select a valid topic and coverage status.", "danger")
                return redirect(url_for("syllabus.teacher_subject_manage", subject_id=subject_id))

            topic = db.execute(
                """
                SELECT t.*
                FROM topics t
                JOIN modules m ON m.id = t.module_id
                JOIN syllabus_versions sv ON sv.id = m.version_id
                WHERE t.id = ? AND sv.subject_id = ?
                """,
                (int(topic_id_raw), subject_id),
            ).fetchone()
            if topic is None:
                abort(404)

            old_status = topic["status"]
            db.execute(
                """
                UPDATE topics
                SET status = ?, teaching_date = ?, remarks = ?, updated_by = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (new_status, teaching_date, remarks, user["id"], topic["id"]),
            )
            db.execute(
                """
                INSERT INTO coverage_history (topic_id, actor_id, old_status, new_status, teaching_date, remarks)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (topic["id"], user["id"], old_status, new_status, teaching_date, remarks),
            )
            log_audit(
                db, user["id"], "topic_coverage", topic["id"], "update_status",
                old_value=old_status, new_value=new_status, reason=remarks or teaching_date,
            )
            db.commit()
            flash(f"Updated '{topic['title']}' to {STATUS_LABELS[new_status]}.", "success")

        elif action == "upload_note":
            topic_id_raw = request.form.get("topic_id", "").strip()
            title = request.form.get("title", "").strip()
            note_file = request.files.get("note_file")

            if not topic_id_raw.isdigit() or len(title) < 2:
                flash("Provide a topic and note title.", "danger")
                return redirect(url_for("syllabus.teacher_subject_manage", subject_id=subject_id))

            topic = db.execute(
                """
                SELECT t.id
                FROM topics t
                JOIN modules m ON m.id = t.module_id
                JOIN syllabus_versions sv ON sv.id = m.version_id
                WHERE t.id = ? AND sv.subject_id = ?
                """,
                (int(topic_id_raw), subject_id),
            ).fetchone()
            if topic is None:
                abort(404)

            if note_file is None or not note_file.filename:
                flash("Choose a PDF, PPT, PPTX, or TXT file to upload.", "danger")
                return redirect(url_for("syllabus.teacher_subject_manage", subject_id=subject_id))

            original_name = secure_filename(note_file.filename)
            ext = Path(original_name).suffix.lower()
            if ext not in ALLOWED_NOTE_EXTENSIONS:
                flash("Only PDF, PPT, PPTX, and TXT note files are permitted.", "danger")
                return redirect(url_for("syllabus.teacher_subject_manage", subject_id=subject_id))

            if not _is_valid_note_content(note_file, ext):
                flash("File contents do not match the selected file format.", "danger")
                return redirect(url_for("syllabus.teacher_subject_manage", subject_id=subject_id))

            upload_dir = Path(current_app.config["UPLOAD_FOLDER"])
            upload_dir.mkdir(parents=True, exist_ok=True)
            stored_name = f"{uuid.uuid4().hex}{ext}"
            dest_path = upload_dir / stored_name
            note_file.save(dest_path)
            size_bytes = dest_path.stat().st_size

            cur = db.execute(
                """
                INSERT INTO topic_notes (
                    topic_id, title, stored_filename, original_filename, file_ext, file_size_bytes, uploaded_by
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (topic["id"], title, stored_name, original_name, ext, size_bytes, user["id"]),
            )
            log_audit(
                db, user["id"], "topic_note", cur.lastrowid, "upload_note",
                new_value=f"topic={topic['id']}, file={original_name}",
            )
            db.commit()
            flash(f"Lecture note '{title}' uploaded.", "success")

        return redirect(url_for("syllabus.teacher_subject_manage", subject_id=subject_id))

    progress = get_subject_progress(db, subject_id)
    history = db.execute(
        """
        SELECT ch.*, t.title AS topic_title, u.full_name AS actor_name
        FROM coverage_history ch
        JOIN topics t ON t.id = ch.topic_id
        JOIN modules m ON m.id = t.module_id
        JOIN syllabus_versions sv ON sv.id = m.version_id
        JOIN users u ON u.id = ch.actor_id
        WHERE sv.subject_id = ?
        ORDER BY ch.id DESC LIMIT 20
        """,
        (subject_id,),
    ).fetchall()

    return render_template("teacher_subject.html", subject=subject, progress=progress, history=history)


# ----------------------------------------------------------------------
# Protected Topic Notes Download (Authorized Users Only)
# ----------------------------------------------------------------------
@syllabus_bp.route("/notes/download/<int:note_id>")
@login_required
def download_note(note_id: int):
    user = get_current_user()
    db = get_db()
    note = db.execute(
        """
        SELECT tn.*, sv.subject_id
        FROM topic_notes tn
        JOIN topics t ON t.id = tn.topic_id
        JOIN modules m ON m.id = t.module_id
        JOIN syllabus_versions sv ON sv.id = m.version_id
        WHERE tn.id = ?
        """,
        (note_id,),
    ).fetchone()
    if note is None:
        abort(404)

    if not _user_can_access_subject(db, user, note["subject_id"]):
        abort(403)

    upload_dir = Path(current_app.config["UPLOAD_FOLDER"])
    if not (upload_dir / note["stored_filename"]).exists():
        abort(404)

    return send_from_directory(
        upload_dir,
        note["stored_filename"],
        as_attachment=True,
        download_name=note["original_filename"],
    )


# ----------------------------------------------------------------------
# Coverage, Pending Topics & Topics-Without-Notes Reports
# ----------------------------------------------------------------------
@syllabus_bp.route("/reports")
@roles_required("teacher", "admin")
def coverage_reports():
    user = get_current_user()
    db = get_db()

    if user["role"] == "teacher":
        subjects = db.execute(
            "SELECT * FROM subjects WHERE teacher_id = ? ORDER BY code", (user["id"],)
        ).fetchall()
    else:
        subjects = db.execute(
            """
            SELECT sub.*, u.full_name AS teacher_name
            FROM subjects sub LEFT JOIN users u ON u.id = sub.teacher_id
            ORDER BY sub.code
            """
        ).fetchall()

    report_rows = []
    for sub in subjects:
        prog = get_subject_progress(db, sub["id"])
        pending_list = []
        missing_notes_list = []
        for m in prog["modules"]:
            for t in m["topics"]:
                if t["topic"]["status"] != "completed":
                    pending_list.append(f"M{m['module']['module_number']}: {t['topic']['title']} ({t['status_label']})")
                if not t["has_notes"]:
                    missing_notes_list.append(f"M{m['module']['module_number']}: {t['topic']['title']}")
        report_rows.append(
            {
                "subject": sub,
                "progress": prog,
                "pending_list": pending_list,
                "missing_notes_list": missing_notes_list,
            }
        )

    versions = db.execute(
        """
        SELECT sv.*, sub.code AS subject_code, u.full_name AS creator_name
        FROM syllabus_versions sv
        JOIN subjects sub ON sub.id = sv.subject_id
        JOIN users u ON u.id = sv.created_by
        ORDER BY sv.id DESC LIMIT 20
        """
    ).fetchall()

    return render_template("reports.html", report_rows=report_rows, versions=versions)
