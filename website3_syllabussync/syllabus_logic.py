"""Calculation helpers for SyllabusSync completion percentages, pending topics, and note gaps."""

import sqlite3

STATUS_LABELS = {
    "not_started": "Pending (Not Yet Confirmed)",
    "in_progress": "In Progress",
    "completed": "Completed",
}


def get_active_version(db: sqlite3.Connection, subject_id: int):
    """Return the active syllabus version for a subject, or the latest version."""
    row = db.execute(
        "SELECT * FROM syllabus_versions WHERE subject_id = ? AND is_active = 1 ORDER BY id DESC LIMIT 1",
        (subject_id,),
    ).fetchone()
    if row is None:
        row = db.execute(
            "SELECT * FROM syllabus_versions WHERE subject_id = ? ORDER BY id DESC LIMIT 1",
            (subject_id,),
        ).fetchone()
    return row


def get_subject_progress(db: sqlite3.Connection, subject_id: int, student_id: int | None = None) -> dict:
    """Build Subject -> Module -> Topic hierarchy with completion % and optional student revision progress."""
    version = get_active_version(db, subject_id)
    if version is None:
        return {
            "version": None,
            "modules": [],
            "total_topics": 0,
            "completed_topics": 0,
            "pending_topics": 0,
            "topics_without_notes": 0,
            "completion_percent": 0.0,
            "student_revised_count": 0,
            "student_revision_percent": 0.0,
        }

    modules_rows = db.execute(
        "SELECT * FROM modules WHERE version_id = ? ORDER BY module_number, id",
        (version["id"],),
    ).fetchall()

    rev_map = {}
    if student_id is not None:
        rev_rows = db.execute(
            "SELECT topic_id, is_revised, personal_note FROM student_revision_progress WHERE student_id = ?",
            (student_id,),
        ).fetchall()
        rev_map = {r["topic_id"]: r for r in rev_rows}

    modules_data = []
    total_topics = 0
    completed_topics = 0
    pending_topics = 0
    topics_without_notes = 0
    student_revised_count = 0

    for mod in modules_rows:
        topics_rows = db.execute(
            "SELECT * FROM topics WHERE module_id = ? ORDER BY topic_order, id",
            (mod["id"],),
        ).fetchall()

        mod_total = len(topics_rows)
        mod_completed = 0
        topic_items = []

        for t in topics_rows:
            notes = db.execute(
                """
                SELECT tn.*, u.full_name AS uploader_name
                FROM topic_notes tn
                JOIN users u ON u.id = tn.uploaded_by
                WHERE tn.topic_id = ?
                ORDER BY tn.id DESC
                """,
                (t["id"],),
            ).fetchall()

            total_topics += 1
            if t["status"] == "completed":
                completed_topics += 1
                mod_completed += 1
            else:
                pending_topics += 1

            if len(notes) == 0:
                topics_without_notes += 1

            rev = rev_map.get(t["id"])
            is_revised = bool(rev["is_revised"]) if rev else False
            personal_note = rev["personal_note"] if rev else ""
            if is_revised:
                student_revised_count += 1

            topic_items.append(
                {
                    "topic": t,
                    "status_label": STATUS_LABELS.get(t["status"], t["status"]),
                    "notes": notes,
                    "has_notes": len(notes) > 0,
                    "is_revised": is_revised,
                    "personal_note": personal_note,
                }
            )

        mod_pct = round((mod_completed / mod_total) * 100.0, 1) if mod_total > 0 else 0.0
        modules_data.append(
            {
                "module": mod,
                "topics": topic_items,
                "total": mod_total,
                "completed": mod_completed,
                "completion_percent": mod_pct,
            }
        )

    subject_pct = round((completed_topics / total_topics) * 100.0, 1) if total_topics > 0 else 0.0
    student_rev_pct = round((student_revised_count / total_topics) * 100.0, 1) if total_topics > 0 else 0.0

    return {
        "version": version,
        "modules": modules_data,
        "total_topics": total_topics,
        "completed_topics": completed_topics,
        "pending_topics": pending_topics,
        "topics_without_notes": topics_without_notes,
        "completion_percent": subject_pct,
        "student_revised_count": student_revised_count,
        "student_revision_percent": student_rev_pct,
    }
