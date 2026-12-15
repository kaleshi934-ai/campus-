"""Tests for attendance recording, rule-based calculation, mark publication, and access control."""

import sys
import tempfile
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from app import create_app
from database.db import get_db


class AttendanceAndMarksTestCase(unittest.TestCase):
    """Verify faculty attendance/marks workflows and student visibility rules."""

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

        with self.app.app_context():
            db = get_db()
            self.cs301_id = db.execute("SELECT id FROM subjects WHERE code = 'MA301'").fetchone()["id"]
            self.student1_id = db.execute("SELECT id FROM users WHERE username = 'KTU24CS001'").fetchone()["id"]
            self.series1_id = db.execute(
                "SELECT id FROM assessment_components WHERE subject_id = ? AND name = 'Series Test 1'",
                (self.cs301_id,),
            ).fetchone()["id"]

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def _login(self, username: str, password: str):
        return self.client.post("/login", data={"username": username, "password": password})

    def _logout(self):
        return self.client.post("/logout")

    def test_faculty_subject_isolation_enforced(self) -> None:
        # faculty2 teaches CS303, not CS301 -> must get 403 on CS301
        self._login("faculty2", "Faculty@123")
        self.assertEqual(self.client.get(f"/faculty/subject/{self.cs301_id}/attendance").status_code, 403)
        self.assertEqual(self.client.get(f"/faculty/subject/{self.cs301_id}/marks").status_code, 403)

    def test_attendance_calculation_and_sync(self) -> None:
        self._login("faculty1", "Faculty@123")

        # Invalid: attended > conducted should not save
        bad_resp = self.client.post(
            f"/faculty/subject/{self.cs301_id}/attendance",
            data={"class_date": "2026-12-10", "hours_conducted": "2", "attended_" + str(self.student1_id): "5"},
            follow_redirects=True,
        )
        self.assertEqual(bad_resp.status_code, 200)
        self.assertIn(b"must be between 0 and 2", bad_resp.data)

        # Valid: 8.5 / 10 hours = 85.0% -> matches 85.0-89.99 slab (8.0 marks in demo scheme)
        ok_resp = self.client.post(
            f"/faculty/subject/{self.cs301_id}/attendance",
            data={"class_date": "2026-12-11", "hours_conducted": "10", f"attended_{self.student1_id}": "8.5"},
            follow_redirects=True,
        )
        self.assertEqual(ok_resp.status_code, 200)
        self.assertIn(b"85.0%", ok_resp.data)

        # Sync attendance marks & publish
        sync_resp = self.client.post(
            f"/faculty/subject/{self.cs301_id}/marks",
            data={"action": "sync_attendance_marks", "publish_attendance": "1"},
            follow_redirects=True,
        )
        self.assertEqual(sync_resp.status_code, 200)
        self.assertIn(b"Synced calculated attendance marks", sync_resp.data)

        # Student sees 85.0% attendance and 8.0 marks
        self._logout()
        self._login("KTU24CS001", "Student@123")
        att_page = self.client.get("/student/attendance")
        self.assertEqual(att_page.status_code, 200)
        self.assertIn(b"85.0%", att_page.data)
        self.assertIn(b"8.0", att_page.data)

        marks_page = self.client.get("/student/marks")
        self.assertEqual(marks_page.status_code, 200)
        self.assertIn(b"8.0", marks_page.data)

    def test_unpublished_marks_hidden_from_student(self) -> None:
        self._login("faculty1", "Faculty@123")

        # Save Series Test 1 as draft (is_published omitted)
        self.client.post(
            f"/faculty/subject/{self.cs301_id}/marks",
            data={
                "action": "save_marks",
                "component_id": str(self.series1_id),
                f"marks_{self.student1_id}": "13.5",
                "reason": "Draft evaluation",
            },
            follow_redirects=True,
        )

        self._logout()
        self._login("KTU24CS001", "Student@123")
        hidden_page = self.client.get("/student/marks")
        self.assertNotIn(b"13.5", hidden_page.data)
        self.assertIn(b"Pending publication", hidden_page.data)

        # Now publish
        self._logout()
        self._login("faculty1", "Faculty@123")
        self.client.post(
            f"/faculty/subject/{self.cs301_id}/marks",
            data={
                "action": "save_marks",
                "component_id": str(self.series1_id),
                f"marks_{self.student1_id}": "13.5",
                "is_published": "1",
                "reason": "Published to students",
            },
            follow_redirects=True,
        )

        self._logout()
        self._login("KTU24CS001", "Student@123")
        visible_page = self.client.get("/student/marks")
        self.assertIn(b"13.5", visible_page.data)


if __name__ == "__main__":
    unittest.main()
