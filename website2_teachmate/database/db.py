"""SQLite database helpers, schema setup, and clearly labelled sample school data for TeachMate."""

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
    """Initialize tables from schema.sql and seed sample data if empty."""
    with app.app_context():
        db = get_db()
        db.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        db.commit()
        seed_demo_data(db)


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
    """Insert an immutable audit entry for absences, substitutions, or rule changes."""
    db.execute(
        """
        INSERT INTO audit_logs (actor_id, entity_type, entity_id, action, old_value, new_value, reason)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (actor_id, entity_type, entity_id, action, str(old_value), str(new_value), reason),
    )


def seed_demo_data(db: sqlite3.Connection) -> None:
    """Insert clearly labelled sample school data when the database has no users."""
    existing = db.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()["cnt"]
    if existing > 0:
        return

    # 1. Sample School Users (hashed passwords)
    users = [
        ("school_admin", "Principal / School Admin (Demo)", "admin@teachmate.demo", generate_password_hash("Admin@123"), "admin", 1),
        ("teacher1", "Ms. Priya Menon (Demo Teacher)", "priya@teachmate.demo", generate_password_hash("Teacher@123"), "teacher", 0),
        ("teacher2", "Mr. Arun Kumar (Demo Teacher)", "arun@teachmate.demo", generate_password_hash("Teacher@123"), "teacher", 1),
        ("teacher3", "Ms. Divya Nair (Demo Teacher)", "divya@teachmate.demo", generate_password_hash("Teacher@123"), "teacher", 0),
        ("teacher4", "Mr. Kiran Das (Demo Teacher)", "kiran@teachmate.demo", generate_password_hash("Teacher@123"), "teacher", 0),
    ]
    db.executemany(
        """
        INSERT INTO users (username, full_name, email, password_hash, role, is_hod)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        users,
    )
    user_ids = {r["username"]: r["id"] for r in db.execute("SELECT id, username FROM users").fetchall()}

    # 2. Configurable School Workload Rules (marked as sample defaults)
    db.execute(
        """
        INSERT INTO school_rules (
            rule_name, max_periods_per_day, max_substitutions_per_week,
            prefer_same_subject_bonus, allow_admin_override, allow_volunteer_withdraw, is_sample
        )
        VALUES (?, ?, ?, ?, 1, 1, 1)
        """,
        ("Default School Policy (Sample)", 5, 4, 30),
    )

    # 3. Sample School Subjects
    subjects = [
        ("MATH", "Mathematics"),
        ("SCI", "Science"),
        ("ENG", "English"),
        ("CS", "Computer Science"),
        ("SOC", "Social Studies"),
    ]
    db.executemany("INSERT INTO subjects (code, name) VALUES (?, ?)", subjects)
    sub_ids = {r["code"]: r["id"] for r in db.execute("SELECT id, code FROM subjects").fetchall()}

    # 4. Teacher Profiles
    profiles = [
        (user_ids["teacher1"], "EMP101", "Mathematics & Science", None, "Available Mon–Fri"),
        (user_ids["teacher2"], "EMP102", "Science & CS", None, "Available Mon–Fri"),
        (user_ids["teacher3"], "EMP103", "English & Social Studies", None, "Available Mon–Fri"),
        (user_ids["teacher4"], "EMP104", "Mathematics & CS", None, "Available Mon–Fri"),
    ]
    db.executemany(
        """
        INSERT INTO teacher_profiles (user_id, employee_code, department, max_periods_per_day_override, availability_note)
        VALUES (?, ?, ?, ?, ?)
        """,
        profiles,
    )

    # 5. Teacher Subject Eligibility / Competencies
    competencies = [
        (user_ids["teacher1"], sub_ids["MATH"], "primary"),
        (user_ids["teacher1"], sub_ids["SCI"], "secondary"),
        (user_ids["teacher2"], sub_ids["SCI"], "primary"),
        (user_ids["teacher2"], sub_ids["CS"], "secondary"),
        (user_ids["teacher3"], sub_ids["ENG"], "primary"),
        (user_ids["teacher3"], sub_ids["SOC"], "secondary"),
        (user_ids["teacher4"], sub_ids["MATH"], "secondary"),
        (user_ids["teacher4"], sub_ids["CS"], "primary"),
    ]
    db.executemany(
        "INSERT INTO teacher_competencies (teacher_id, subject_id, expertise_level) VALUES (?, ?, ?)",
        competencies,
    )

    # 6. School Classes
    for cls_name in ("Grade 8A", "Grade 9B", "Grade 10A"):
        db.execute("INSERT INTO school_classes (name) VALUES (?)", (cls_name,))
    cls_ids = {r["name"]: r["id"] for r in db.execute("SELECT id, name FROM school_classes").fetchall()}

    # 7. Sample Weekly Timetable (Mon=1 .. Fri=5, Periods 1..6)
    # Deliberately leaves free periods so substitute allocation has eligible free teachers!
    sample_slots = [
        # Monday (day 1)
        (1, 1, cls_ids["Grade 8A"], sub_ids["MATH"], user_ids["teacher1"]),
        (1, 1, cls_ids["Grade 9B"], sub_ids["ENG"], user_ids["teacher3"]),
        (1, 2, cls_ids["Grade 8A"], sub_ids["SCI"], user_ids["teacher2"]),
        (1, 2, cls_ids["Grade 10A"], sub_ids["MATH"], user_ids["teacher1"]),
        (1, 3, cls_ids["Grade 9B"], sub_ids["CS"], user_ids["teacher4"]),
        (1, 4, cls_ids["Grade 10A"], sub_ids["ENG"], user_ids["teacher3"]),
        # Tuesday (day 2)
        (2, 1, cls_ids["Grade 10A"], sub_ids["MATH"], user_ids["teacher1"]),
        (2, 2, cls_ids["Grade 8A"], sub_ids["CS"], user_ids["teacher4"]),
        (2, 3, cls_ids["Grade 9B"], sub_ids["SCI"], user_ids["teacher2"]),
        # Wednesday (day 3)
        (3, 1, cls_ids["Grade 8A"], sub_ids["MATH"], user_ids["teacher1"]),
        (3, 2, cls_ids["Grade 9B"], sub_ids["ENG"], user_ids["teacher3"]),
        (3, 3, cls_ids["Grade 10A"], sub_ids["SCI"], user_ids["teacher2"]),
        # Thursday (day 4)
        (4, 1, cls_ids["Grade 9B"], sub_ids["MATH"], user_ids["teacher1"]),
        (4, 2, cls_ids["Grade 10A"], sub_ids["CS"], user_ids["teacher4"]),
        # Friday (day 5)
        (5, 1, cls_ids["Grade 8A"], sub_ids["ENG"], user_ids["teacher3"]),
        (5, 2, cls_ids["Grade 9B"], sub_ids["MATH"], user_ids["teacher1"]),
        (5, 3, cls_ids["Grade 10A"], sub_ids["SCI"], user_ids["teacher2"]),
    ]
    db.executemany(
        """
        INSERT INTO timetable_slots (day_of_week, period_number, class_id, subject_id, teacher_id)
        VALUES (?, ?, ?, ?, ?)
        """,
        sample_slots,
    )

    log_audit(
        db,
        actor_id=user_ids["school_admin"],
        entity_type="system",
        entity_id=0,
        action="seed_demo_data",
        new_value="Initialized sample TeachMate school dataset",
        reason="Initial standalone setup",
    )
    db.commit()
