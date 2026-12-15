"""Tests for 6-subject enrollment, activity certificate uploads, advisor verification, corrections, and reports."""

import io
import sys
import tempfile
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from app import create_app
from database.db import get_db


class WorkflowsTestCase(unittest.TestCase):
    """Verify 6-subject setup, certificate uploads, corrections, and reporting."""

    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        upload_dir = Path(self.tmp_dir.name) / "uploads"
        upload_dir.mkdir(parents=True, exist_ok=True)
        self.app = create_app(
            {
                "TESTING": True,
                "WTF_CSRF_ENABLED": False,
                "DATABASE_PATH": str(Path(self.tmp_dir.name) / "test_academic360.db"),
                "UPLOAD_FOLDER": str(upload_dir),
            }
        )
        self.client = self.app.test_client()

        with self.app.app_context():
            db = get_db()
            self.ma301_id = db.execute("SELECT id FROM subjects WHERE code = 'MA301'").fetchone()["id"]
            self.grp1_id = db.execute("SELECT id FROM activity_categories WHERE group_code = 'GRP-1'").fetchone()["id"]
            self.batch_id = db.execute("SELECT id FROM batches WHERE name = '2024-2028'").fetchone()["id"]

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def _login(self, username: str, password: str):
        return self.client.post("/login", data={"username": username, "password": password})

    def _logout(self):
        return self.client.post("/logout")

    def test_six_subjects_enrolled_for_demo_student(self) -> None:
        self._login("KTU24CS001", "Student@123")
        resp = self.client.get("/student/dashboard")
        self.assertEqual(resp.status_code, 200)
        for keyword in (b"Maths", b"COA", b"OS", b"DBMS", b"Economics", b"SC"):
            self.assertIn(keyword, resp.data)

    def test_new_student_can_self_enroll_in_all_six_subjects(self) -> None:
        self.client.post(
            "/register",
            data={
                "username": "KTU24CS055",
                "register_number": "KTU24CS055",
                "full_name": "Self Enroll Student",
                "email": "selfenroll@academic360.demo",
                "batch_id": str(self.batch_id),
                "semester": "3",
                "password": "Password@123",
                "confirm_password": "Password@123",
            },
        )
        self._login("KTU24CS055", "Password@123")
        resp = self.client.post("/student/enroll", data={"action": "enroll_all"}, follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Enrolled in 6 subject(s)", resp.data)

    def test_activity_certificate_upload_validation_and_advisor_verification(self) -> None:
        self._login("KTU24CS001", "Student@123")

        # 1. Reject disguised fake PDF (bad magic bytes)
        bad_resp = self.client.post(
            "/student/activities",
            data={
                "category_id": str(self.grp1_id),
                "title": "Fake Certificate",
                "activity_date": "2026-11-20",
                "claimed_points": "20",
                "certificate": (io.BytesIO(b"<script>alert(1)</script>"), "fake.pdf"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertIn(b"do not match a valid PDF, PNG, or JPEG", bad_resp.data)

        # 2. Upload valid PDF certificate -> stays pending (not auto-approved)
        ok_resp = self.client.post(
            "/student/activities",
            data={
                "category_id": str(self.grp1_id),
                "title": "National Hackathon Certificate",
                "activity_date": "2026-11-25",
                "claimed_points": "25",
                "certificate": (io.BytesIO(b"%PDF-1.4\n%Valid sample PDF\n"), "hackathon.pdf"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(ok_resp.status_code, 200)
        self.assertIn(b"Pending Advisor", ok_resp.data)

        with self.app.app_context():
            sub_id = get_db().execute("SELECT id FROM activity_submissions LIMIT 1").fetchone()["id"]

        # 3. Other student & non-advisor faculty cannot download certificate
        self._logout()
        self._login("KTU24CS002", "Student@123")
        self.assertEqual(self.client.get(f"/activity/evidence/{sub_id}").status_code, 403)

        self._logout()
        self._login("faculty2", "Faculty@123")
        self.assertEqual(self.client.get("/faculty/activities").status_code, 403)
        self.assertEqual(self.client.get(f"/activity/evidence/{sub_id}").status_code, 403)

        # 4. Assigned advisor (faculty1) can download and approve
        self._logout()
        self._login("faculty1", "Faculty@123")
        dl_resp = self.client.get(f"/activity/evidence/{sub_id}")
        self.assertEqual(dl_resp.status_code, 200)
        dl_resp.close()

        verify_resp = self.client.post(
            "/faculty/activities",
            data={
                "submission_id": str(sub_id),
                "approved_points": "25",
                "advisor_remarks": "Verified original certificate",
                "decision": "approved",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Approved (25.0 pts)", verify_resp.data)

        # 5. Student now sees 25 approved and 75 remaining (out of 100)
        self._logout()
        self._login("KTU24CS001", "Student@123")
        act_page = self.client.get("/student/activities")
        self.assertIn(b"25.0", act_page.data)
        self.assertIn(b"75.0", act_page.data)

    def test_correction_request_and_reports_workflow(self) -> None:
        self._login("KTU24CS001", "Student@123")
        sub_resp = self.client.post(
            "/student/corrections",
            data={
                "subject_id": str(self.ma301_id),
                "record_type": "marks",
                "current_reported_value": "10.0",
                "requested_value": "13.0",
                "reason": "Question 2 marks were missed in totaling",
            },
            follow_redirects=True,
        )
        self.assertEqual(sub_resp.status_code, 200)
        self.assertIn(b"Pending", sub_resp.data)

        with self.app.app_context():
            req_id = get_db().execute("SELECT id FROM correction_requests LIMIT 1").fetchone()["id"]

        # Wrong faculty cannot review MA301 request
        self._logout()
        self._login("faculty2", "Faculty@123")
        bad_review = self.client.post(
            "/faculty/corrections",
            data={"request_id": str(req_id), "status": "approved", "faculty_remarks": "Unauthorized"},
        )
        self.assertEqual(bad_review.status_code, 403)

        # Correct faculty (faculty1) approves
        self._logout()
        self._login("faculty1", "Faculty@123")
        rev_resp = self.client.post(
            "/faculty/corrections",
            data={
                "request_id": str(req_id),
                "status": "approved",
                "faculty_remarks": "Verified answer script, updated to 13",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Approved", rev_resp.data)

        # Reports accessible for faculty & admin
        self.assertEqual(self.client.get("/reports").status_code, 200)
        self._logout()
        self._login("admin1", "Admin@123")
        admin_rep = self.client.get("/reports")
        self.assertEqual(admin_rep.status_code, 200)
        self.assertIn(b"Complete System Audit History", admin_rep.data)


if __name__ == "__main__":
    unittest.main()
