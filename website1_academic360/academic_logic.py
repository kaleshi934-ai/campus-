"""Pure, configurable calculation helpers for KTU Academic360."""

import sqlite3


def calculate_subject_attendance(
    db: sqlite3.Connection,
    student_id: int,
    subject_id: int,
    scheme_id: int,
    min_required_percent: float = 75.0,
) -> dict:
    """Compute attendance totals, percentage, eligibility, and rule-based attendance marks."""
    totals = db.execute(
        """
        SELECT COALESCE(SUM(hours_conducted), 0.0) AS conducted,
               COALESCE(SUM(hours_attended), 0.0) AS attended,
               COUNT(*) AS session_count
        FROM attendance_records
        WHERE student_id = ? AND subject_id = ?
        """,
        (student_id, subject_id),
    ).fetchone()

    conducted = float(totals["conducted"])
    attended = float(totals["attended"])
    session_count = int(totals["session_count"])

    if conducted <= 0:
        return {
            "session_count": 0,
            "hours_conducted": 0.0,
            "hours_attended": 0.0,
            "percentage": None,
            "attendance_marks": 0.0,
            "rule_used": "No classes recorded yet",
            "meets_minimum": None,
        }

    percentage = round((attended / conducted) * 100.0, 2)

    # Prefer subject-specific attendance mark rules if configured; otherwise fall back to scheme rules.
    rules = db.execute(
        """
        SELECT min_percent, max_percent, marks_awarded
        FROM attendance_mark_rules
        WHERE subject_id = ?
        ORDER BY min_percent DESC
        """,
        (subject_id,),
    ).fetchall()
    rule_scope = "Subject rule"

    if not rules:
        rules = db.execute(
            """
            SELECT min_percent, max_percent, marks_awarded
            FROM attendance_mark_rules
            WHERE scheme_id = ? AND subject_id IS NULL
            ORDER BY min_percent DESC
            """,
            (scheme_id,),
        ).fetchall()
        rule_scope = "Scheme rule"

    attendance_marks = 0.0
    matched_rule_text = "No matching attendance mark slab configured"
    for rule in rules:
        if float(rule["min_percent"]) <= percentage <= float(rule["max_percent"]):
            attendance_marks = float(rule["marks_awarded"])
            matched_rule_text = (
                f"{rule_scope}: {rule['min_percent']}%–{rule['max_percent']}% -> {attendance_marks} marks"
            )
            break

    return {
        "session_count": session_count,
        "hours_conducted": round(conducted, 2),
        "hours_attended": round(attended, 2),
        "percentage": percentage,
        "attendance_marks": attendance_marks,
        "rule_used": matched_rule_text,
        "meets_minimum": percentage >= float(min_required_percent),
    }


def calculate_subject_marks(
    db: sqlite3.Connection,
    student_id: int,
    subject_id: int,
    include_unpublished: bool = False,
) -> dict:
    """Return component-wise marks breakdown and current total for a student in a subject."""
    components = db.execute(
        """
        SELECT ac.id, ac.name, ac.max_marks, ac.weightage, ac.is_attendance_component,
               sm.marks_obtained, sm.is_published, sm.updated_at
        FROM assessment_components ac
        LEFT JOIN student_marks sm
               ON sm.component_id = ac.id AND sm.student_id = ?
        WHERE ac.subject_id = ?
        ORDER BY ac.is_attendance_component ASC, ac.id ASC
        """,
        (student_id, subject_id),
    ).fetchall()

    items = []
    earned_total = 0.0
    max_total = 0.0
    published_max_total = 0.0

    for comp in components:
        max_m = float(comp["max_marks"])
        weight = float(comp["weightage"])
        max_total += max_m * weight

        has_entry = comp["marks_obtained"] is not None
        is_published = bool(comp["is_published"]) if has_entry else False
        visible = has_entry and (include_unpublished or is_published)

        if visible:
            raw_marks = float(comp["marks_obtained"])
            weighted_marks = round(raw_marks * weight, 2)
            earned_total += weighted_marks
            if is_published:
                published_max_total += max_m * weight
        else:
            raw_marks = None
            weighted_marks = None

        items.append(
            {
                "component_id": comp["id"],
                "name": comp["name"],
                "max_marks": max_m,
                "weightage": weight,
                "is_attendance_component": bool(comp["is_attendance_component"]),
                "has_entry": has_entry,
                "is_published": is_published,
                "marks_obtained": raw_marks if visible else None,
                "weighted_marks": weighted_marks,
                "updated_at": comp["updated_at"],
            }
        )

    return {
        "components": items,
        "earned_total": round(earned_total, 2),
        "max_total": round(max_total, 2),
        "published_max_total": round(published_max_total, 2),
    }
