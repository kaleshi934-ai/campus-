"""Tests for SQLite schema seeding, authentication, roles, and admin management."""

import sys
import tempfile
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from app import create_app
from database.db import get_db


class AuthAndDatabaseTestCase(unittest.TestCase):
    """Verify database initialization, auth, role guards, and admin CRUD."""

    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.app = create_app(
            {
                "TESTING": True,
                "WTF_CSRF_ENABLED": False,
                "DATABASE_PATH": str(Path(self.tmp_dir.name) / "test_academic360.db"),
            }
        )
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def _login(self, username: str, password: str):
        return self.client.post(
            "/login",
            data={"username": username, "password": password},
            follow_redirects=False,
        )

    def test_passwords_are_hashed_and_demo_data_seeded(self) -> None:
        with self.app.app_context():
            db = get_db()
            row = db.execute("SELECT password_hash FROM users WHERE username = 'admin1'").fetchone()
            self.assertIsNotNone(row)
            self.assertNotEqual(row["password_hash"], "Admin@123")
            self.assertTrue(len(row["password_hash"]) > 20)

    def test_invalid_login_rejected(self) -> None:
        resp = self._login("KTU24CS001", "WrongPassword")
        self.assertEqual(resp.status_code, 401)

    def test_student_login_and_role_isolation(self) -> None:
        resp = self._login("KTU24CS001", "Student@123")
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/student/dashboard", resp.headers["Location"])

        dash = self.client.get("/student/dashboard")
        self.assertEqual(dash.status_code, 200)
        self.assertIn(b"KTU24CS001", dash.data)

        # Student must be blocked from faculty & admin routes
        self.assertEqual(self.client.get("/faculty/dashboard").status_code, 403)
        self.assertEqual(self.client.get("/admin/dashboard").status_code, 403)
        self.assertEqual(self.client.get("/admin/manage").status_code, 403)

    def test_student_registration_flow(self) -> None:
        with self.app.app_context():
            batch_id = get_db().execute("SELECT id FROM batches LIMIT 1").fetchone()["id"]

        resp = self.client.post(
            "/register",
            data={
                "username": "KTU24CS099",
                "register_number": "KTU24CS099",
                "full_name": "New Demo Student",
                "email": "newstudent@academic360.demo",
                "batch_id": str(batch_id),
                "semester": "3",
                "password": "Password@123",
                "confirm_password": "Password@123",
            },
            follow_redirects=False,
        )
        self.assertEqual(resp.status_code, 302)

        login_resp = self._login("KTU24CS099", "Password@123")
        self.assertEqual(login_resp.status_code, 302)

    def test_admin_can_add_scheme_and_subject(self) -> None:
        self._login("admin1", "Admin@123")
        resp = self.client.post(
            "/admin/manage",
            data={
                "action": "add_scheme",
                "code": "KTU-2026-TEST",
                "name": "KTU 2026 Test Scheme",
                "min_attendance_percent": "75",
                "required_activity_points": "100",
                "description": "Test configurable scheme",
            },
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"KTU-2026-TEST", resp.data)


if __name__ == "__main__":
    unittest.main()
