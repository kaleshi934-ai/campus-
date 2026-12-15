"""SQLite database helpers, initialization, and clearly labelled demo data seeding."""

import sqlite3
from pathlib import Path
from flask import current_app, g
from werkzeug.security import generate_password_hash

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def get_db() -> sqlite3.Connection:
    """Open a per-request SQLite connection with foreign keys enabled."""
    if "db" not in g:
        db_path = Path(current_app.config["DATABASE_PATH"])
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        g.db = conn
    return g.db


def close_db(_error=None) -> None:
    """Close the SQLite connection at the end of a request."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(app) -> None:
    """Create database tables from schema.sql and seed sample data if empty."""
    with app.app_context():
        db = get_db()
        schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
        db.executescript(schema_sql)
        db.commit()
        seed_demo_data(db)
        ensure_six_subjects_for_demo_db(db)


def log_audit(
    db: sqlite3.Connection,
    actor_id: int,
    entity_type: str,
    entity_id: int,
    action: str,
    old_value: str = "",
    new_value: str = "",
    reason: str = "",
) -> None:
    """Record an immutable audit entry for marks, attendance, approvals, or rules."""
    db.execute(
        """
        INSERT INTO audit_logs (actor_id, entity_type, entity_id, action, old_value, new_value, reason)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (actor_id, entity_type, entity_id, action, str(old_value), str(new_value), reason),
    )


def seed_demo_data(db: sqlite3.Connection) -> None:
    """Insert clearly labelled sample/demo data only when the database has no users yet."""
    existing = db.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()["cnt"]
    if existing > 0:
        return

    # 1. Sample Users (Passwords are always hashed, never stored in plain text)
    users = [
        ("admin1", "College Academic Admin (Demo)", "admin@academic360.demo", generate_password_hash("Admin@123"), "admin", 0),
        ("faculty1", "Prof. Anitha Nair (Demo Advisor)", "anitha@academic360.demo", generate_password_hash("Faculty@123"), "faculty", 1),
        ("faculty2", "Prof. Rajesh Menon (Demo Faculty)", "rajesh@academic360.demo", generate_password_hash("Faculty@123"), "faculty", 0),
        ("KTU24CS001", "Aarav Krishna (Demo Student)", "aarav@academic360.demo", generate_password_hash("Student@123"), "student", 0),
        ("KTU24CS002", "Meera Thomas (Demo Student)", "meera@academic360.demo", generate_password_hash("Student@123"), "student", 0),
    ]
    db.executemany(
        """
        INSERT INTO users (username, full_name, email, password_hash, role, is_advisor)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        users,
    )

    user_ids = {
        row["username"]: row["id"]
        for row in db.execute("SELECT id, username FROM users").fetchall()
    }

    # 2. Sample Configurable Schemes (explicitly marked as sample placeholders)
    db.execute(
        """
        INSERT INTO schemes (code, name, description, min_attendance_percent, required_activity_points, is_sample)
        VALUES (?, ?, ?, ?, ?, 1)
        """,
        (
            "KTU-2024-SAMPLE",
            "KTU 2024 Regulation (Sample Config)",
            "Sample configurable scheme for demo use. Confirm exact boundaries with official institutional rules.",
            75.0,
            100,
        ),
    )
    db.execute(
        """
        INSERT INTO schemes (code, name, description, min_attendance_percent, required_activity_points, is_sample)
        VALUES (?, ?, ?, ?, ?, 1)
        """,
        (
            "KTU-2019-SAMPLE",
            "KTU 2019 Regulation (Sample Config)",
            "Sample 2019 scheme configuration for comparison across admission batches.",
            75.0,
            100,
        ),
    )

    scheme_2024_id = db.execute(
        "SELECT id FROM schemes WHERE code = ?", ("KTU-2024-SAMPLE",)
    ).fetchone()["id"]
    scheme_2019_id = db.execute(
        "SELECT id FROM schemes WHERE code = ?", ("KTU-2019-SAMPLE",)
    ).fetchone()["id"]

    # 3. Sample Attendance Mark Slabs (configurable per scheme/subject)
    sample_slabs = [
        (scheme_2024_id, None, 90.0, 100.0, 10.0),
        (scheme_2024_id, None, 85.0, 89.99, 8.0),
        (scheme_2024_id, None, 80.0, 84.99, 6.0),
        (scheme_2024_id, None, 75.0, 79.99, 4.0),
        (scheme_2024_id, None, 0.0, 74.99, 0.0),
    ]
    db.executemany(
        """
        INSERT INTO attendance_mark_rules (scheme_id, subject_id, min_percent, max_percent, marks_awarded)
        VALUES (?, ?, ?, ?, ?)
        """,
        sample_slabs,
    )

    # 4. Sample Admission Batches
    db.execute(
        "INSERT INTO batches (name, branch, scheme_id) VALUES (?, ?, ?)",
        ("2024-2028", "Computer Science & Engineering", scheme_2024_id),
    )
    db.execute(
        "INSERT INTO batches (name, branch, scheme_id) VALUES (?, ?, ?)",
        ("2022-2026", "Computer Science & Engineering", scheme_2019_id),
    )
    batch_2024_id = db.execute(
        "SELECT id FROM batches WHERE name = ? AND branch = ?",
        ("2024-2028", "Computer Science & Engineering"),
    ).fetchone()["id"]

    # 5. Student Profiles
    db.executemany(
        """
        INSERT INTO student_profiles (user_id, register_number, batch_id, current_semester, advisor_id)
        VALUES (?, ?, ?, ?, ?)
        """,
        [
            (user_ids["KTU24CS001"], "KTU24CS001", batch_2024_id, 3, user_ids["faculty1"]),
            (user_ids["KTU24CS002"], "KTU24CS002", batch_2024_id, 3, user_ids["faculty1"]),
        ],
    )

    # 6. Sample Subjects (6 subjects: Maths, COA, OS, DBMS, Economics, SC)
    subjects = [
        ("MA301", "Maths (Engineering Mathematics) (Sample)", 3, "Computer Science & Engineering", scheme_2024_id, user_ids["faculty1"], 50.0),
        ("CS302", "COA (Computer Organization & Architecture) (Sample)", 3, "Computer Science & Engineering", scheme_2024_id, user_ids["faculty2"], 50.0),
        ("CS304", "OS (Operating Systems) (Sample)", 3, "Computer Science & Engineering", scheme_2024_id, user_ids["faculty1"], 50.0),
        ("CS303", "DBMS (Database Management Systems) (Sample)", 3, "Computer Science & Engineering", scheme_2024_id, user_ids["faculty2"], 50.0),
        ("HU300", "Economics (Engineering Economics) (Sample)", 3, "Computer Science & Engineering", scheme_2024_id, user_ids["faculty1"], 50.0),
        ("CS306", "SC (Soft Computing) (Sample)", 3, "Computer Science & Engineering", scheme_2024_id, user_ids["faculty2"], 50.0),
    ]
    db.executemany(
        """
        INSERT INTO subjects (code, name, semester, branch, scheme_id, faculty_id, max_internal_marks)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        subjects,
    )
    subject_rows = db.execute("SELECT id, code FROM subjects").fetchall()
    subject_ids = {r["code"]: r["id"] for r in subject_rows}

    # 7. Enroll both demo students in all 6 sample subjects
    enrollments = [
        (user_ids[stu], sub_id)
        for stu in ("KTU24CS001", "KTU24CS002")
        for sub_id in subject_ids.values()
    ]
    db.executemany(
        "INSERT INTO enrollments (student_id, subject_id) VALUES (?, ?)",
        enrollments,
    )

    # 8. Sample Assessment Components per Subject
    for sub_id in subject_ids.values():
        db.executemany(
            """
            INSERT INTO assessment_components (subject_id, name, max_marks, weightage, is_attendance_component)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (sub_id, "Series Test 1", 15.0, 1.0, 0),
                (sub_id, "Series Test 2", 15.0, 1.0, 0),
                (sub_id, "Assignment / Lab", 10.0, 1.0, 0),
                (sub_id, "Attendance", 10.0, 1.0, 1),
            ],
        )

    # 9. Sample Activity Point Categories (configurable per scheme)
    db.executemany(
        """
        INSERT INTO activity_categories (scheme_id, group_code, group_name, max_group_points)
        VALUES (?, ?, ?, ?)
        """,
        [
            (scheme_2024_id, "GRP-1", "Technical & Innovation Events (Sample)", 40),
            (scheme_2024_id, "GRP-2", "Sports, Arts & Cultural (Sample)", 40),
            (scheme_2024_id, "GRP-3", "NSS / Community & Leadership (Sample)", 40),
        ],
    )

    log_audit(
        db,
        actor_id=user_ids["admin1"],
        entity_type="system",
        entity_id=0,
        action="seed_demo_data",
        new_value="Initialized sample KTU Academic360 dataset",
        reason="Initial prototype setup",
    )
    db.commit()



def ensure_six_subjects_for_demo_db(db: sqlite3.Connection) -> None:
    """Safely ensure the 6 sample subjects (Maths, COA, OS, DBMS, Economics, SC) exist on existing demo DBs."""
    scheme = db.execute(
        "SELECT id FROM schemes WHERE code = ?", ("KTU-2024-SAMPLE",)
    ).fetchone()
    if scheme is None:
        return

    scheme_id = scheme["id"]
    faculty1 = db.execute("SELECT id FROM users WHERE username = 'faculty1'").fetchone()
    faculty2 = db.execute("SELECT id FROM users WHERE username = 'faculty2'").fetchone()
    if faculty1 is None or faculty2 is None:
        return

    desired_subjects = [
        ("MA301", "Maths (Engineering Mathematics) (Sample)", 3, "Computer Science & Engineering", faculty1["id"], 50.0),
        ("CS302", "COA (Computer Organization & Architecture) (Sample)", 3, "Computer Science & Engineering", faculty2["id"], 50.0),
        ("CS304", "OS (Operating Systems) (Sample)", 3, "Computer Science & Engineering", faculty1["id"], 50.0),
        ("CS303", "DBMS (Database Management Systems) (Sample)", 3, "Computer Science & Engineering", faculty2["id"], 50.0),
        ("HU300", "Economics (Engineering Economics) (Sample)", 3, "Computer Science & Engineering", faculty1["id"], 50.0),
        ("CS306", "SC (Soft Computing) (Sample)", 3, "Computer Science & Engineering", faculty2["id"], 50.0),
    ]

    # Remove unused initial CS301 placeholder if MA301 wasn't created yet and CS301 has no student data
    ma_exists = db.execute(
        "SELECT id FROM subjects WHERE code = 'MA301' AND scheme_id = ?", (scheme_id,)
    ).fetchone()
    if ma_exists is None:
        cs301 = db.execute(
            "SELECT id FROM subjects WHERE code = 'CS301' AND scheme_id = ?", (scheme_id,)
        ).fetchone()
        if cs301 is not None:
            has_att = db.execute("SELECT 1 FROM attendance_records WHERE subject_id = ? LIMIT 1", (cs301["id"],)).fetchone()
            has_corr = db.execute("SELECT 1 FROM correction_requests WHERE subject_id = ? LIMIT 1", (cs301["id"],)).fetchone()
            has_marks = db.execute(
                """
                SELECT 1 FROM student_marks sm
                JOIN assessment_components ac ON ac.id = sm.component_id
                WHERE ac.subject_id = ? LIMIT 1
                """,
                (cs301["id"],),
            ).fetchone()
            if not has_att and not has_corr and not has_marks:
                db.execute("DELETE FROM subjects WHERE id = ?", (cs301["id"],))

    for code, name, sem, branch, fac_id, max_int in desired_subjects:
        sub = db.execute(
            "SELECT id FROM subjects WHERE code = ? AND scheme_id = ?", (code, scheme_id)
        ).fetchone()
        if sub is None:
            cur = db.execute(
                """
                INSERT INTO subjects (code, name, semester, branch, scheme_id, faculty_id, max_internal_marks)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (code, name, sem, branch, scheme_id, fac_id, max_int),
            )
            sub_id = cur.lastrowid
            db.executemany(
                """
                INSERT INTO assessment_components (subject_id, name, max_marks, weightage, is_attendance_component)
                VALUES (?, ?, ?, ?, ?)
                """,
                [
                    (sub_id, "Series Test 1", 15.0, 1.0, 0),
                    (sub_id, "Series Test 2", 15.0, 1.0, 0),
                    (sub_id, "Assignment / Lab", 10.0, 1.0, 0),
                    (sub_id, "Attendance", 10.0, 1.0, 1),
                ],
            )
        else:
            sub_id = sub["id"]

        for stu_username in ("KTU24CS001", "KTU24CS002"):
            stu = db.execute("SELECT id FROM users WHERE username = ?", (stu_username,)).fetchone()
            if stu is not None:
                db.execute(
                    "INSERT OR IGNORE INTO enrollments (student_id, subject_id) VALUES (?, ?)",
                    (stu["id"], sub_id),
                )

    db.commit()
