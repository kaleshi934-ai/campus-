"""Transparent, rule-based eligibility filtering and fairness ranking for TeachMate."""

from datetime import date, timedelta
import sqlite3


def _week_bounds(target_date_str: str) -> tuple[str, str]:
    """Return (monday_iso, friday_iso) for the week containing target_date_str."""
    d = date.fromisoformat(target_date_str)
    monday = d - timedelta(days=d.weekday())
    friday = monday + timedelta(days=4)
    return monday.isoformat(), friday.isoformat()


def _parse_absent_periods(raw: str) -> set[int]:
    """Parse comma-separated period numbers like '2, 3' into a set of ints."""
    result = set()
    for part in (raw or "").split(","):
        part = part.strip()
        if part.isdigit():
            result.add(int(part))
    return result


def get_school_rules(db: sqlite3.Connection) -> sqlite3.Row:
    """Return the active configurable school workload rules."""
    return db.execute("SELECT * FROM school_rules ORDER BY id LIMIT 1").fetchone()


def teacher_periods_on_date(
    db: sqlite3.Connection, teacher_id: int, target_date: str, day_of_week: int
) -> set[int]:
    """Return all period numbers the teacher is occupied on target_date (regular + approved subs)."""
    # Exclude slots where this teacher themselves was absent? No, occupied means scheduled or subbing,
    # and if absent they fail the presence constraint anyway.
    regular = db.execute(
        "SELECT period_number FROM timetable_slots WHERE teacher_id = ? AND day_of_week = ?",
        (teacher_id, day_of_week),
    ).fetchall()
    subs = db.execute(
        """
        SELECT vp.period_number
        FROM substitute_assignments sa
        JOIN vacant_periods vp ON vp.id = sa.vacancy_id
        WHERE sa.substitute_teacher_id = ? AND vp.vacancy_date = ?
        """,
        (teacher_id, target_date),
    ).fetchall()
    occupied = {int(r["period_number"]) for r in regular}
    occupied.update(int(r["period_number"]) for r in subs)
    return occupied


def teacher_weekly_substitutions(
    db: sqlite3.Connection, teacher_id: int, target_date: str
) -> int:
    """Count approved substitute assignments for teacher in the same Mon-Fri week."""
    mon, fri = _week_bounds(target_date)
    row = db.execute(
        """
        SELECT COUNT(*) AS cnt
        FROM substitute_assignments sa
        JOIN vacant_periods vp ON vp.id = sa.vacancy_id
        WHERE sa.substitute_teacher_id = ?
          AND vp.vacancy_date BETWEEN ? AND ?
        """,
        (teacher_id, mon, fri),
    ).fetchone()
    return int(row["cnt"])


def is_teacher_present_for_period(
    db: sqlite3.Connection, teacher_id: int, target_date: str, period_number: int
) -> bool:
    """Return False if teacher reported full-day absence or period absence covering period_number."""
    att = db.execute(
        "SELECT status, absent_periods FROM teacher_attendance WHERE teacher_id = ? AND attendance_date = ?",
        (teacher_id, target_date),
    ).fetchone()
    if att is None or att["status"] == "present":
        return True
    if att["status"] == "full_day_absent":
        return False
    if att["status"] == "period_absent":
        return period_number not in _parse_absent_periods(att["absent_periods"])
    return True


def evaluate_candidates_for_vacancy(db: sqlite3.Connection, vacancy_id: int) -> dict:
    """
    Evaluate all active teachers for a vacant period.

    Returns:
        {
            "vacancy": Row,
            "rules": Row,
            "eligible": [dict, ...],       # sorted highest fairness score first
            "ineligible": [dict, ...],     # free/non-free teachers with explicit block reasons
        }
    """
    vacancy = db.execute(
        """
        SELECT vp.*, sc.name AS class_name, s.code AS subject_code, s.name AS subject_name,
               u.full_name AS absent_teacher_name
        FROM vacant_periods vp
        JOIN school_classes sc ON sc.id = vp.class_id
        JOIN subjects s ON s.id = vp.subject_id
        JOIN users u ON u.id = vp.absent_teacher_id
        WHERE vp.id = ?
        """,
        (vacancy_id,),
    ).fetchone()
    if vacancy is None:
        return {"vacancy": None, "rules": None, "eligible": [], "ineligible": []}

    rules = get_school_rules(db)
    teachers = db.execute(
        """
        SELECT u.id, u.username, u.full_name, tp.employee_code, tp.department,
               tp.max_periods_per_day_override
        FROM users u
        LEFT JOIN teacher_profiles tp ON tp.user_id = u.id
        WHERE u.role = 'teacher' AND u.is_active = 1 AND u.id != ?
        ORDER BY u.full_name
        """,
        (vacancy["absent_teacher_id"],),
    ).fetchall()

    volunteers = {
        row["teacher_id"]: row
        for row in db.execute(
            "SELECT * FROM substitute_volunteers WHERE vacancy_id = ? AND status = 'volunteered'",
            (vacancy_id,),
        ).fetchall()
    }

    eligible = []
    ineligible = []

    for t in teachers:
        tid = t["id"]
        hard_failures = []

        # 1. Presence check
        if not is_teacher_present_for_period(db, tid, vacancy["vacancy_date"], vacancy["period_number"]):
            hard_failures.append("Reported absent for this period/date")

        # 2. Timetable & simultaneous substitution conflict check
        occupied = teacher_periods_on_date(db, tid, vacancy["vacancy_date"], vacancy["day_of_week"])
        has_conflict = vacancy["period_number"] in occupied
        if has_conflict:
            hard_failures.append(f"Busy during Period {vacancy['period_number']} (timetable or existing assignment)")

        # 3. Subject competency / eligibility check
        comp = db.execute(
            "SELECT expertise_level FROM teacher_competencies WHERE teacher_id = ? AND subject_id = ?",
            (tid, vacancy["subject_id"]),
        ).fetchone()
        if comp is None:
            hard_failures.append(f"Not listed as eligible for {vacancy['subject_name']}")

        # 4. Daily & weekly workload limits
        max_day = int(t["max_periods_per_day_override"] or rules["max_periods_per_day"])
        periods_today = len(occupied)
        if periods_today >= max_day:
            hard_failures.append(f"Daily workload limit reached ({periods_today}/{max_day} periods)")

        weekly_subs = teacher_weekly_substitutions(db, tid, vacancy["vacancy_date"])
        max_week_subs = int(rules["max_substitutions_per_week"])
        if weekly_subs >= max_week_subs:
            hard_failures.append(f"Weekly substitution limit reached ({weekly_subs}/{max_week_subs})")

        vol_row = volunteers.get(tid)
        volunteered = vol_row is not None

        if hard_failures:
            ineligible.append(
                {
                    "teacher": t,
                    "has_conflict": has_conflict,
                    "volunteered": volunteered,
                    "reasons": hard_failures,
                    "periods_today": periods_today,
                    "weekly_subs": weekly_subs,
                }
            )
            continue

        # Transparent, rule-based fairness ranking score
        score = 100.0
        explanation = ["Base: 100"]

        bonus = int(rules["prefer_same_subject_bonus"])
        if comp["expertise_level"] == "primary":
            score += bonus
            explanation.append(f"Primary subject match (+{bonus})")
        else:
            sec_bonus = bonus // 2
            score += sec_bonus
            explanation.append(f"Secondary subject match (+{sec_bonus})")

        day_penalty = periods_today * 10
        if day_penalty:
            score -= day_penalty
            explanation.append(f"{periods_today} period(s) today (-{day_penalty})")

        week_penalty = weekly_subs * 8
        if week_penalty:
            score -= week_penalty
            explanation.append(f"{weekly_subs} sub(s) this week (-{week_penalty})")

        adjacent_count = sum(
            1 for adj in (vacancy["period_number"] - 1, vacancy["period_number"] + 1) if adj in occupied
        )
        if adjacent_count:
            adj_penalty = adjacent_count * 12
            score -= adj_penalty
            explanation.append(f"{adjacent_count} consecutive period(s) (-{adj_penalty})")

        if volunteered:
            score += 15
            explanation.append("Volunteered (+15)")

        eligible.append(
            {
                "teacher": t,
                "expertise_level": comp["expertise_level"],
                "volunteered": volunteered,
                "volunteer_note": vol_row["note"] if vol_row else "",
                "periods_today": periods_today,
                "weekly_subs": weekly_subs,
                "score": round(score, 1),
                "explanation": " · ".join(explanation),
            }
        )

    eligible.sort(key=lambda item: (-item["score"], item["periods_today"], item["weekly_subs"], item["teacher"]["full_name"]))
    return {
        "vacancy": vacancy,
        "rules": rules,
        "eligible": eligible,
        "ineligible": ineligible,
    }
