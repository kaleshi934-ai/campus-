"""SQLite identity & membership database helpers for the EduSphere Portal."""

import sqlite3
from pathlib import Path
from flask import current_app, g
from werkzeug.security import generate_password_hash

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def get_db() -> sqlite3.Connection:
    """Open per-request connection to edusphere_portal.db."""
    if "db" not in g:
        db_path = Path(current_app.config["DATABASE_PATH"])
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        g.db = conn
    return g.db


def close_db(_error=None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(app) -> None:
    """Create EduSphere portal tables and seed clearly scoped demo identities."""
    with app.app_context():
        db = get_db()
        db.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        db.commit()
        seed_demo_portal_users(db)


def log_portal_event(db: sqlite3.Connection, portal_user_id: int | None, action: str, details: str = "") -> None:
    db.execute(
        "INSERT INTO portal_audit_logs (portal_user_id, action, details) VALUES (?, ?, ?)",
        (portal_user_id, action, details),
    )


def seed_demo_portal_users(db: sqlite3.Connection) -> None:
    """Seed distinct college, school, and platform demo accounts preserving role boundaries."""
    if db.execute("SELECT COUNT(*) AS cnt FROM portal_users").fetchone()["cnt"] > 0:
        return

    users = [
        ("edusphere_admin", "EduSphere Multi-Campus Admin (Demo)", "portal_admin@edusphere.demo", generate_password_hash("EduSphere@123"), "Multi-Institution Demo"),
        ("aarav_ktu", "Aarav Krishna (KTU Student Demo)", "aarav@edusphere.demo", generate_password_hash("Student@123"), "KTU Engineering College"),
        ("anitha_ktu", "Prof. Anitha Nair (KTU Faculty Demo)", "anitha@edusphere.demo", generate_password_hash("Faculty@123"), "KTU Engineering College"),
        ("priya_school", "Ms. Priya Menon (School Teacher Demo)", "priya@edusphere.demo", generate_password_hash("Teacher@123"), "Partner High School"),
        ("principal_school", "School Principal / Admin (Demo)", "principal@edusphere.demo", generate_password_hash("Admin@123"), "Partner High School"),
    ]
    db.executemany(
        """
        INSERT INTO portal_users (username, full_name, email, password_hash, institution_type)
        VALUES (?, ?, ?, ?, ?)
        """,
        users,
    )
    uid = {r["username"]: r["id"] for r in db.execute("SELECT id, username FROM portal_users").fetchall()}

    # Explicit module memberships: college roles are NEVER conflated with school roles!
    memberships = [
        # Platform demo admin has explicit admin access to all 3 modules
        (uid["edusphere_admin"], "academic360", "admin", "admin1", "KTU College Admin"),
        (uid["edusphere_admin"], "teachmate", "admin", "school_admin", "Partner School Admin"),
        (uid["edusphere_admin"], "syllabussync", "admin", "hod_admin", "Academic HOD / Admin"),
        # KTU student -> Academic360 + SyllabusSync ONLY (NO TeachMate!)
        (uid["aarav_ktu"], "academic360", "student", "KTU24CS001", "KTU College Student"),
        (uid["aarav_ktu"], "syllabussync", "student", "syl_student1", "SyllabusSync Student"),
        # KTU faculty -> Academic360 (faculty) + SyllabusSync (teacher) ONLY (NO TeachMate!)
        (uid["anitha_ktu"], "academic360", "faculty", "faculty1", "KTU Course Faculty & Advisor"),
        (uid["anitha_ktu"], "syllabussync", "teacher", "syl_teacher1", "SyllabusSync Subject Teacher"),
        # School teacher -> TeachMate ONLY (NO Academic360 or SyllabusSync!)
        (uid["priya_school"], "teachmate", "teacher", "teacher1", "School Teacher"),
        # School principal/admin -> TeachMate ONLY
        (uid["principal_school"], "teachmate", "admin", "school_admin", "School Principal / Admin"),
    ]
    db.executemany(
        """
        INSERT INTO module_memberships (portal_user_id, module_key, module_role, target_username, institution_label)
        VALUES (?, ?, ?, ?, ?)
        """,
        memberships,
    )

    log_portal_event(db, uid["edusphere_admin"], "seed_portal", "Seeded scoped EduSphere portal accounts")
    db.commit()
