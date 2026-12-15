"""Blueprint for teacher attendance/absences, vacant periods, volunteer board, approvals, and reports."""

from datetime import date, timedelta
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from allocation_engine import (
    evaluate_candidates_for_vacancy,
    get_school_rules,
    is_teacher_present_for_period,
    teacher_periods_on_date,
)
from auth import get_current_user, roles_required
from database.db import get_db, log_audit

sub_bp = Blueprint("sub", __name__)


def _default_week_range() -> tuple[str, str]:
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    friday = monday + timedelta(days=4)
    return monday.isoformat(), friday.isoformat()


def _count_weekdays_in_range(start_d: date, end_d: date) -> dict[int, int]:
    """Count occurrences of each weekday (1=Mon..5=Fri) between start_d and end_d inclusive."""
    counts = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}
    cur = start_d
    while cur <= end_d:
        wd = cur.weekday() + 1
        if wd in counts:
            counts[wd] += 1
        cur += timedelta(days=1)
    return counts


# ----------------------------------------------------------------------
# Teacher Attendance / Absence Submission & Automatic Vacancy Detection
# ----------------------------------------------------------------------
@sub_bp.route("/teacher/attendance", methods=["GET", "POST"])
@roles_required("teacher")
def teacher_attendance():
    user = get_current_user()
    db = get_db()

    if request.method == "POST":
        att_date_raw = request.form.get("attendance_date", "").strip()
        status = request.form.get("status", "").strip()
        reason = request.form.get("reason", "").strip()
        selected_periods = sorted(
            {int(p) for p in request.form.getlist("absent_periods") if p.isdigit() and 1 <= int(p) <= 8}
        )

        try:
            att_date = date.fromisoformat(att_date_raw)
        except ValueError:
            flash("Please provide a valid date (YYYY-MM-DD).", "danger")
            return redirect(url_for("sub.teacher_attendance"))

        if status not in {"present", "full_day_absent", "period_absent"}:
            flash("Invalid attendance status.", "danger")
            return redirect(url_for("sub.teacher_attendance"))

        if status == "period_absent" and not selected_periods:
            flash("Select at least one period when reporting period-wise absence.", "danger")
            return redirect(url_for("sub.teacher_attendance"))

        if att_date.weekday() >= 5:
            flash("School timetable runs Monday to Friday. Please choose a weekday.", "warning")
            return redirect(url_for("sub.teacher_attendance"))

        day_of_week = att_date.weekday() + 1
        absent_periods_str = ",".join(str(p) for p in selected_periods) if status == "period_absent" else ""

        existing = db.execute(
            "SELECT id FROM teacher_attendance WHERE teacher_id = ? AND attendance_date = ?",
            (user["id"], att_date_raw),
        ).fetchone()

        if existing:
            absence_id = existing["id"]
            db.execute(
                """
                UPDATE teacher_attendance
                SET status = ?, absent_periods = ?, reason = ?, submitted_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (status, absent_periods_str, reason, absence_id),
            )
        else:
            cur = db.execute(
                """
                INSERT INTO teacher_attendance (teacher_id, attendance_date, status, absent_periods, reason)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user["id"], att_date_raw, status, absent_periods_str, reason),
            )
            absence_id = cur.lastrowid

        # Determine which timetable slots are affected on this weekday
        slots = db.execute(
            "SELECT * FROM timetable_slots WHERE teacher_id = ? AND day_of_week = ?",
            (user["id"], day_of_week),
        ).fetchall()

        affected_periods = set()
        if status == "full_day_absent":
            affected_periods = {int(s["period_number"]) for s in slots}
        elif status == "period_absent":
            affected_periods = set(selected_periods)

        # Cancel any still-open vacancies that are no longer affected
        open_existing = db.execute(
            "SELECT id, period_number FROM vacant_periods WHERE absence_id = ? AND status = 'open'",
            (absence_id,),
        ).fetchall()
        for ov in open_existing:
            if int(ov["period_number"]) not in affected_periods:
                db.execute("UPDATE vacant_periods SET status = 'cancelled' WHERE id = ?", (ov["id"],))

        # Create or re-open affected vacant periods
        created_vacancies = 0
        for s in slots:
            if int(s["period_number"]) not in affected_periods:
                continue
            existing_vac = db.execute(
                "SELECT id, status FROM vacant_periods WHERE vacancy_date = ? AND period_number = ? AND class_id = ?",
                (att_date_raw, s["period_number"], s["class_id"]),
            ).fetchone()
            if existing_vac is None:
                db.execute(
                    """
                    INSERT INTO vacant_periods (
                        absence_id, vacancy_date, day_of_week, period_number,
                        class_id, subject_id, absent_teacher_id, status
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'open')
                    """,
                    (absence_id, att_date_raw, day_of_week, s["period_number"], s["class_id"], s["subject_id"], user["id"]),
                )
                created_vacancies += 1
            elif existing_vac["status"] == "cancelled":
                db.execute(
                    "UPDATE vacant_periods SET status = 'open', absence_id = ? WHERE id = ?",
                    (absence_id, existing_vac["id"]),
                )
                created_vacancies += 1

        log_audit(
            db,
            actor_id=user["id"],
            entity_type="teacher_attendance",
            entity_id=absence_id,
            action="submit_attendance",
            new_value=f"{att_date_raw}: {status} (periods={absent_periods_str or 'all'}, vacancies={created_vacancies})",
            reason=reason or "Teacher attendance submission",
        )
        db.commit()

        if status == "present":
            flash(f"Marked Present for {att_date_raw}.", "success")
        else:
            flash(
                f"Absence recorded for {att_date_raw}. {created_vacancies} vacant period(s) identified for substitution.",
                "success",
            )
        return redirect(url_for("sub.teacher_attendance"))

    history = db.execute(
        "SELECT * FROM teacher_attendance WHERE teacher_id = ? ORDER BY attendance_date DESC LIMIT 15",
        (user["id"],),
    ).fetchall()
    return render_template("teacher_attendance.html", history=history, today_str=date.today().isoformat())


# ----------------------------------------------------------------------
# Teacher Vacant Periods & Volunteer Board
# ----------------------------------------------------------------------
@sub_bp.route("/teacher/vacancies", methods=["GET", "POST"])
@roles_required("teacher")
def teacher_vacancies():
    user = get_current_user()
    db = get_db()
    rules = get_school_rules(db)

    if request.method == "POST":
        vacancy_id_raw = request.form.get("vacancy_id", "").strip()
        action = request.form.get("action", "").strip()
        note = request.form.get("note", "").strip()

        if not vacancy_id_raw.isdigit() or action not in {"volunteer", "withdraw"}:
            flash("Invalid volunteer action.", "danger")
            return redirect(url_for("sub.teacher_vacancies"))

        vacancy_id = int(vacancy_id_raw)
        evaluation = evaluate_candidates_for_vacancy(db, vacancy_id)
        vacancy = evaluation["vacancy"]
        if vacancy is None or vacancy["status"] != "open":
            flash("That vacant period is no longer open.", "warning")
            return redirect(url_for("sub.teacher_vacancies"))

        if action == "withdraw":
            if not rules["allow_volunteer_withdraw"]:
                flash("Withdrawing volunteer requests is disabled by school policy.", "danger")
                return redirect(url_for("sub.teacher_vacancies"))
            db.execute(
                """
                UPDATE substitute_volunteers
                SET status = 'withdrawn', updated_at = CURRENT_TIMESTAMP
                WHERE vacancy_id = ? AND teacher_id = ?
                """,
                (vacancy_id, user["id"]),
            )
            log_audit(db, user["id"], "volunteer", vacancy_id, "withdraw", new_value="withdrawn")
            db.commit()
            flash("Volunteer request withdrawn.", "info")
            return redirect(url_for("sub.teacher_vacancies"))

        # Confirm teacher passes all hard eligibility rules before accepting volunteer
        is_eligible = any(c["teacher"]["id"] == user["id"] for c in evaluation["eligible"])
        if not is_eligible:
            flash("You are not eligible to volunteer for this period (conflict, subject, or workload limit).", "danger")
            return redirect(url_for("sub.teacher_vacancies"))

        existing = db.execute(
            "SELECT id FROM substitute_volunteers WHERE vacancy_id = ? AND teacher_id = ?",
            (vacancy_id, user["id"]),
        ).fetchone()
        if existing:
            db.execute(
                """
                UPDATE substitute_volunteers
                SET status = 'volunteered', note = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (note, existing["id"]),
            )
        else:
            db.execute(
                """
                INSERT INTO substitute_volunteers (vacancy_id, teacher_id, status, note)
                VALUES (?, ?, 'volunteered', ?)
                """,
                (vacancy_id, user["id"], note),
            )
        log_audit(db, user["id"], "volunteer", vacancy_id, "volunteer", new_value=note or "volunteered")
        db.commit()
        flash("Volunteer request submitted! Waiting for administrator approval.", "success")
        return redirect(url_for("sub.teacher_vacancies"))

    open_vacancies = db.execute(
        "SELECT id FROM vacant_periods WHERE status = 'open' ORDER BY vacancy_date, period_number"
    ).fetchall()

    board_items = []
    for vrow in open_vacancies:
        ev = evaluate_candidates_for_vacancy(db, vrow["id"])
        vac = ev["vacancy"]
        if vac["absent_teacher_id"] == user["id"]:
            continue

        eligible_entry = next((c for c in ev["eligible"] if c["teacher"]["id"] == user["id"]), None)
        ineligible_entry = next((c for c in ev["ineligible"] if c["teacher"]["id"] == user["id"]), None)
        my_vol = db.execute(
            "SELECT status, note FROM substitute_volunteers WHERE vacancy_id = ? AND teacher_id = ?",
            (vac["id"], user["id"]),
        ).fetchone()

        board_items.append(
            {
                "vacancy": vac,
                "is_eligible": eligible_entry is not None,
                "eligible_info": eligible_entry,
                "ineligible_reasons": ineligible_entry["reasons"] if ineligible_entry else [],
                "my_volunteer_status": my_vol["status"] if my_vol else None,
            }
        )

    return render_template("teacher_vacancies.html", board_items=board_items, rules=rules)


# ----------------------------------------------------------------------
# Teacher Substitution History & Workload Report
# ----------------------------------------------------------------------
@sub_bp.route("/teacher/history")
@roles_required("teacher")
def teacher_history():
    user = get_current_user()
    db = get_db()
    assignments = db.execute(
        """
        SELECT sa.*, vp.vacancy_date, vp.day_of_week, vp.period_number,
               sc.name AS class_name, s.code AS subject_code, s.name AS subject_name,
               abs_t.full_name AS absent_teacher_name, adm.full_name AS assigned_by_name
        FROM substitute_assignments sa
        JOIN vacant_periods vp ON vp.id = sa.vacancy_id
        JOIN school_classes sc ON sc.id = vp.class_id
        JOIN subjects s ON s.id = vp.subject_id
        JOIN users abs_t ON abs_t.id = vp.absent_teacher_id
        JOIN users adm ON adm.id = sa.assigned_by
        WHERE sa.substitute_teacher_id = ?
        ORDER BY vp.vacancy_date DESC, vp.period_number
        """,
        (user["id"],),
    ).fetchall()
    return render_template("teacher_history.html", assignments=assignments)


@sub_bp.route("/teacher/workload")
@roles_required("teacher")
def teacher_workload():
    user = get_current_user()
    db = get_db()
    default_start, default_end = _default_week_range()
    start_str = request.args.get("start_date", default_start)
    end_str = request.args.get("end_date", default_end)

    try:
        start_d = date.fromisoformat(start_str)
        end_d = date.fromisoformat(end_str)
    except ValueError:
        start_str, end_str = default_start, default_end
        start_d, end_d = date.fromisoformat(start_str), date.fromisoformat(end_str)

    if end_d < start_d:
        start_d, end_d = end_d, start_d
        start_str, end_str = start_d.isoformat(), end_d.isoformat()

    wd_counts = _count_weekdays_in_range(start_d, end_d)
    slots = db.execute("SELECT day_of_week FROM timetable_slots WHERE teacher_id = ?", (user["id"],)).fetchall()
    regular_periods = sum(wd_counts.get(int(s["day_of_week"]), 0) for s in slots)

    subs_in_range = db.execute(
        """
        SELECT sa.*, vp.vacancy_date, vp.period_number, sc.name AS class_name, s.name AS subject_name
        FROM substitute_assignments sa
        JOIN vacant_periods vp ON vp.id = sa.vacancy_id
        JOIN school_classes sc ON sc.id = vp.class_id
        JOIN subjects s ON s.id = vp.subject_id
        WHERE sa.substitute_teacher_id = ? AND vp.vacancy_date BETWEEN ? AND ?
        ORDER BY vp.vacancy_date, vp.period_number
        """,
        (user["id"], start_str, end_str),
    ).fetchall()

    return render_template(
        "teacher_workload.html",
        start_date=start_str,
        end_date=end_str,
        regular_periods=regular_periods,
        sub_count=len(subs_in_range),
        total_periods=regular_periods + len(subs_in_range),
        subs_in_range=subs_in_range,
    )


# ----------------------------------------------------------------------
# Admin Absence Review, Substitute Approval / Override & Workload Reports
# ----------------------------------------------------------------------
@sub_bp.route("/admin/allocations", methods=["GET", "POST"])
@roles_required("admin")
def admin_allocations():
    admin_user = get_current_user()
    db = get_db()
    rules = get_school_rules(db)

    if request.method == "POST":
        vacancy_id_raw = request.form.get("vacancy_id", "").strip()
        teacher_id_raw = request.form.get("teacher_id", "").strip()
        is_override = request.form.get("is_override") == "1"
        override_reason = request.form.get("override_reason", "").strip()

        if not vacancy_id_raw.isdigit() or not teacher_id_raw.isdigit():
            flash("Select both a vacancy and a substitute teacher.", "danger")
            return redirect(url_for("sub.admin_allocations"))

        vacancy_id = int(vacancy_id_raw)
        teacher_id = int(teacher_id_raw)

        evaluation = evaluate_candidates_for_vacancy(db, vacancy_id)
        vacancy = evaluation["vacancy"]
        if vacancy is None or vacancy["status"] != "open":
            flash("This vacant period is already assigned or cancelled.", "warning")
            return redirect(url_for("sub.admin_allocations"))

        if teacher_id == vacancy["absent_teacher_id"]:
            flash("Cannot assign the absent teacher to cover their own absence.", "danger")
            return redirect(url_for("sub.admin_allocations"))

        # Never allow double-booking or assigning an absent teacher, even on override!
        if not is_teacher_present_for_period(db, teacher_id, vacancy["vacancy_date"], vacancy["period_number"]):
            flash("Selected teacher is absent for that period and cannot be assigned.", "danger")
            return redirect(url_for("sub.admin_allocations"))

        occupied = teacher_periods_on_date(db, teacher_id, vacancy["vacancy_date"], vacancy["day_of_week"])
        if vacancy["period_number"] in occupied:
            flash("Conflict blocked: selected teacher is already scheduled or assigned in that period.", "danger")
            return redirect(url_for("sub.admin_allocations"))

        eligible_match = next((c for c in evaluation["eligible"] if c["teacher"]["id"] == teacher_id), None)

        if eligible_match is None:
            if not is_override:
                flash("Selected teacher is not in the eligible list. Use Override with a documented reason if permitted.", "danger")
                return redirect(url_for("sub.admin_allocations"))
            if not rules["allow_admin_override"]:
                flash("Administrator override is currently disabled by school rules.", "danger")
                return redirect(url_for("sub.admin_allocations"))
            if len(override_reason) < 5:
                flash("Please enter a clear override reason (at least 5 characters).", "danger")
                return redirect(url_for("sub.admin_allocations"))
            score = 0.0
            override_flag = 1
        else:
            score = eligible_match["score"]
            override_flag = 0
            override_reason = ""

        cur = db.execute(
            """
            INSERT INTO substitute_assignments (
                vacancy_id, substitute_teacher_id, assigned_by, is_override, override_reason, recommendation_score
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (vacancy_id, teacher_id, admin_user["id"], override_flag, override_reason, score),
        )
        db.execute("UPDATE vacant_periods SET status = 'assigned' WHERE id = ?", (vacancy_id,))
        log_audit(
            db,
            actor_id=admin_user["id"],
            entity_type="substitute_assignment",
            entity_id=cur.lastrowid,
            action="override_assign" if override_flag else "approve_substitute",
            new_value=f"vacancy={vacancy_id}, sub_teacher={teacher_id}, score={score}",
            reason=override_reason or "Approved rule-based recommendation",
        )
        db.commit()
        flash("Substitute teacher assignment approved and recorded.", "success")
        return redirect(url_for("sub.admin_allocations"))

    absences = db.execute(
        """
        SELECT ta.*, u.full_name AS teacher_name
        FROM teacher_attendance ta
        JOIN users u ON u.id = ta.teacher_id
        WHERE ta.status != 'present'
        ORDER BY ta.attendance_date DESC, ta.id DESC
        LIMIT 15
        """
    ).fetchall()

    open_vacancies = db.execute(
        "SELECT id FROM vacant_periods WHERE status = 'open' ORDER BY vacancy_date, period_number"
    ).fetchall()
    open_evaluations = [evaluate_candidates_for_vacancy(db, v["id"]) for v in open_vacancies]

    recent_assignments = db.execute(
        """
        SELECT sa.*, vp.vacancy_date, vp.period_number, sc.name AS class_name, s.name AS subject_name,
               abs_t.full_name AS absent_teacher_name, sub_t.full_name AS substitute_teacher_name
        FROM substitute_assignments sa
        JOIN vacant_periods vp ON vp.id = sa.vacancy_id
        JOIN school_classes sc ON sc.id = vp.class_id
        JOIN subjects s ON s.id = vp.subject_id
        JOIN users abs_t ON abs_t.id = vp.absent_teacher_id
        JOIN users sub_t ON sub_t.id = sa.substitute_teacher_id
        ORDER BY sa.id DESC LIMIT 20
        """
    ).fetchall()

    return render_template(
        "admin_allocations.html",
        absences=absences,
        open_evaluations=open_evaluations,
        recent_assignments=recent_assignments,
        rules=rules,
    )


@sub_bp.route("/admin/reports")
@roles_required("admin")
def admin_reports():
    db = get_db()
    default_start, default_end = _default_week_range()
    start_str = request.args.get("start_date", default_start)
    end_str = request.args.get("end_date", default_end)

    try:
        start_d = date.fromisoformat(start_str)
        end_d = date.fromisoformat(end_str)
    except ValueError:
        start_str, end_str = default_start, default_end
        start_d, end_d = date.fromisoformat(start_str), date.fromisoformat(end_str)

    if end_d < start_d:
        start_d, end_d = end_d, start_d
        start_str, end_str = start_d.isoformat(), end_d.isoformat()

    wd_counts = _count_weekdays_in_range(start_d, end_d)
    teachers = db.execute(
        """
        SELECT u.id, u.full_name, tp.employee_code, tp.department
        FROM users u LEFT JOIN teacher_profiles tp ON tp.user_id = u.id
        WHERE u.role = 'teacher'
        ORDER BY u.full_name
        """
    ).fetchall()

    teacher_workloads = []
    for t in teachers:
        slots = db.execute("SELECT day_of_week FROM timetable_slots WHERE teacher_id = ?", (t["id"],)).fetchall()
        reg_count = sum(wd_counts.get(int(s["day_of_week"]), 0) for s in slots)
        sub_count = db.execute(
            """
            SELECT COUNT(*) AS cnt
            FROM substitute_assignments sa
            JOIN vacant_periods vp ON vp.id = sa.vacancy_id
            WHERE sa.substitute_teacher_id = ? AND vp.vacancy_date BETWEEN ? AND ?
            """,
            (t["id"], start_str, end_str),
        ).fetchone()["cnt"]
        teacher_workloads.append(
            {
                "teacher": t,
                "regular_periods": reg_count,
                "substitutions": sub_count,
                "total_load": reg_count + sub_count,
            }
        )

    allocations = db.execute(
        """
        SELECT sa.*, vp.vacancy_date, vp.period_number, sc.name AS class_name, s.name AS subject_name,
               abs_t.full_name AS absent_teacher_name, sub_t.full_name AS substitute_teacher_name
        FROM substitute_assignments sa
        JOIN vacant_periods vp ON vp.id = sa.vacancy_id
        JOIN school_classes sc ON sc.id = vp.class_id
        JOIN subjects s ON s.id = vp.subject_id
        JOIN users abs_t ON abs_t.id = vp.absent_teacher_id
        JOIN users sub_t ON sub_t.id = sa.substitute_teacher_id
        WHERE vp.vacancy_date BETWEEN ? AND ?
        ORDER BY vp.vacancy_date DESC, vp.period_number
        """,
        (start_str, end_str),
    ).fetchall()

    return render_template(
        "admin_reports.html",
        start_date=start_str,
        end_date=end_str,
        teacher_workloads=teacher_workloads,
        allocations=allocations,
    )
