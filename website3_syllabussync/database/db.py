"""SQLite database helpers, schema setup, and clearly labelled sample syllabus seeding."""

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
    """Create tables from schema.sql and seed sample data if empty."""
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
    """Insert an immutable audit entry."""
    db.execute(
        """
        INSERT INTO audit_logs (actor_id, entity_type, entity_id, action, old_value, new_value, reason)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (actor_id, entity_type, entity_id, action, str(old_value), str(new_value), reason),
    )


def seed_demo_data(db: sqlite3.Connection) -> None:
    """Insert clearly labelled sample syllabus data when the database has no users."""
    existing = db.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()["cnt"]
    if existing > 0:
        return

    # 1. Sample Users (passwords hashed)
    users = [
        ("hod_admin", "Dr. Kavitha Rao (Demo HOD/Admin)", "hod@syllabussync.demo", generate_password_hash("Admin@123"), "admin", 1),
        ("syl_teacher1", "Prof. Vivek Sharma (Demo Teacher)", "vivek@syllabussync.demo", generate_password_hash("Teacher@123"), "teacher", 0),
        ("syl_teacher2", "Prof. Nisha Paul (Demo Teacher)", "nisha@syllabussync.demo", generate_password_hash("Teacher@123"), "teacher", 0),
        ("syl_student1", "Rohan Varma (Demo Student)", "rohan@syllabussync.demo", generate_password_hash("Student@123"), "student", 0),
        ("syl_student2", "Sneha George (Demo Student)", "sneha@syllabussync.demo", generate_password_hash("Student@123"), "student", 0),
    ]
    db.executemany(
        "INSERT INTO users (username, full_name, email, password_hash, role, is_hod) VALUES (?, ?, ?, ?, ?, ?)",
        users,
    )
    user_ids = {r["username"]: r["id"] for r in db.execute("SELECT id, username FROM users").fetchall()}

    # 2. Sample Subjects
    subjects = [
        ("CS304", "Operating Systems (Sample Syllabus)", 5, "Computer Science", user_ids["syl_teacher1"]),
        ("CS303", "Database Management Systems (Sample Syllabus)", 5, "Computer Science", user_ids["syl_teacher2"]),
    ]
    db.executemany(
        "INSERT INTO subjects (code, name, semester, department, teacher_id) VALUES (?, ?, ?, ?, ?)",
        subjects,
    )
    sub_ids = {r["code"]: r["id"] for r in db.execute("SELECT id, code FROM subjects").fetchall()}

    # 3. Enroll both sample students
    for stu in ("syl_student1", "syl_student2"):
        for sub_id in sub_ids.values():
            db.execute("INSERT INTO enrollments (student_id, subject_id) VALUES (?, ?)", (user_ids[stu], sub_id))

    # 4. Official Syllabus Versions (marked clearly as sample placeholders)
    db.execute(
        """
        INSERT INTO syllabus_versions (subject_id, version_label, change_summary, is_active, created_by)
        VALUES (?, ?, ?, 1, ?)
        """,
        (sub_ids["CS304"], "v1.0 (Sample Official)", "Initial sample institutional syllabus", user_ids["hod_admin"]),
    )
    db.execute(
        """
        INSERT INTO syllabus_versions (subject_id, version_label, change_summary, is_active, created_by)
        VALUES (?, ?, ?, 1, ?)
        """,
        (sub_ids["CS303"], "v1.0 (Sample Official)", "Initial sample institutional syllabus", user_ids["hod_admin"]),
    )
    ver_os = db.execute("SELECT id FROM syllabus_versions WHERE subject_id = ?", (sub_ids["CS304"],)).fetchone()["id"]
    ver_dbms = db.execute("SELECT id FROM syllabus_versions WHERE subject_id = ?", (sub_ids["CS303"],)).fetchone()["id"]

    # 5. Modules & Topics for Operating Systems
    db.execute("INSERT INTO modules (version_id, module_number, title) VALUES (?, 1, 'Process Management (Sample)')", (ver_os,))
    db.execute("INSERT INTO modules (version_id, module_number, title) VALUES (?, 2, 'Memory Management (Sample)')", (ver_os,))
    os_m1 = db.execute("SELECT id FROM modules WHERE version_id = ? AND module_number = 1", (ver_os,)).fetchone()["id"]
    os_m2 = db.execute("SELECT id FROM modules WHERE version_id = ? AND module_number = 2", (ver_os,)).fetchone()["id"]

    db.executemany(
        "INSERT INTO topics (module_id, topic_order, title, subtopics, status) VALUES (?, ?, ?, ?, ?)",
        [
            (os_m1, 1, "OS Structure & System Calls", "Kernel modes, system call flow", "completed"),
            (os_m1, 2, "Process Scheduling Algorithms", "FCFS, SJF, Round Robin", "in_progress"),
            (os_m1, 3, "Inter-Process Communication", "Pipes, shared memory, semaphores", "not_started"),
            (os_m2, 1, "Paging & Segmentation", "Page tables, TLB, address translation", "not_started"),
            (os_m2, 2, "Virtual Memory & Page Replacement", "FIFO, LRU, Optimal", "not_started"),
        ],
    )

    # 6. Modules & Topics for DBMS
    db.execute("INSERT INTO modules (version_id, module_number, title) VALUES (?, 1, 'Relational Model & SQL (Sample)')", (ver_dbms,))
    dbms_m1 = db.execute("SELECT id FROM modules WHERE version_id = ? AND module_number = 1", (ver_dbms,)).fetchone()["id"]
    db.executemany(
        "INSERT INTO topics (module_id, topic_order, title, subtopics, status) VALUES (?, ?, ?, ?, ?)",
        [
            (dbms_m1, 1, "ER Modeling & Keys", "Entities, relationships, primary/foreign keys", "completed"),
            (dbms_m1, 2, "Normalization (1NF–BCNF)", "Functional dependencies, decomposition", "not_started"),
        ],
    )

    log_audit(
        db,
        actor_id=user_ids["hod_admin"],
        entity_type="system",
        entity_id=0,
        action="seed_demo_data",
        new_value="Initialized sample SyllabusSync dataset",
        reason="Initial standalone setup",
    )
    db.commit()
