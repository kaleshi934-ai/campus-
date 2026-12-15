"""Core tests for TeachMate: database seeding, auth, role guards, timetable conflict prevention."""

import sys
import tempfile
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from app import create_app
from database.db import get_db


class TeachMateCoreTestCase(unittest.TestCase):
    """Verify TeachMate auth, role isolation, and timetable double-booking prevention."""

    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.app = create_app(
            {
                "TESTING": True,
                "WTF_CSRF_ENABLED": False,
                "DATABASE_PATH": str(Path(self.tmp_dir.name) / "test_teachmate.db"),
            }
        )
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def _login(self, username: str, password: str):
        return self.client.post("/login", data={"username": username, "password": password})

    def test_passwords_hashed_and_teacher_role_guard(self) -> None:
        with self.app.app_context():
            row = get_db().execute("SELECT password_hash FROM users WHERE username = 'school_admin'").fetchone()
            self.assertNotEqual(row["password_hash"], "Admin@123")

        self._login("teacher1", "Teacher@123")
        dash = self.client.get("/teacher/dashboard")
        self.assertEqual(dash.status_code, 200)
        self.assertIn(b"EMP101", dash.data)

        # Teacher cannot access admin routes
        self.assertEqual(self.client.get("/admin/dashboard").status_code, 403)
        self.assertEqual(self.client.get("/admin/teachers").status_code, 403)
        self.assertEqual(self.client.get("/admin/timetable").status_code, 403)

    def test_timetable_prevents_double_booking(self) -> None:
        with self.app.app_context():
            db = get_db()
            teacher1_id = db.execute("SELECT id FROM users WHERE username = 'teacher1'").fetchone()["id"]
            grade10_id = db.execute("SELECT id FROM school_classes WHERE name = 'Grade 10A'").fetchone()["id"]
            math_id = db.execute("SELECT id FROM subjects WHERE code = 'MATH'").fetchone()["id"]

        self._login("school_admin", "Admin@123")
        # teacher1 already teaches Grade 8A on Day 1 Period 1 -> assigning teacher1 to Grade 10A Day 1 Period 1 must be blocked!
        resp = self.client.post(
            "/admin/timetable",
            data={
                "action": "add_slot",
                "day_of_week": "1",
                "period_number": "1",
                "class_id": str(grade10_id),
                "subject_id": str(math_id),
                "teacher_id": str(teacher1_id),
            },
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"already assigned to another class in that period", resp.data)


if __name__ == "__main__":
    unittest.main()
