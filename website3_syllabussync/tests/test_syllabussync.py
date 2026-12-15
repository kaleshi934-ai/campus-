"""Tests for SyllabusSync: coverage vs revision separation, file validation, access control, and reports."""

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


class SyllabusSyncWorkflowTestCase(unittest.TestCase):
    """Verify SyllabusSync permissions, separate revision tracking, notes upload, and reports."""

    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        upload_dir = Path(self.tmp_dir.name) / "uploads"
        upload_dir.mkdir(parents=True, exist_ok=True)
        self.app = create_app(
            {
                "TESTING": True,
                "WTF_CSRF_ENABLED": False,
                "DATABASE_PATH": str(Path(self.tmp_dir.name) / "test_syllabussync.db"),
                "UPLOAD_FOLDER": str(upload_dir),
            }
        )
        self.client = self.app.test_client()

        with self.app.app_context():
            db = get_db()
            self.os_id = db.execute("SELECT id FROM subjects WHERE code = 'CS304'").fetchone()["id"]
            self.dbms_id = db.execute("SELECT id FROM subjects WHERE code = 'CS303'").fetchone()["id"]
            self.ipc_topic_id = db.execute(
                "SELECT id FROM topics WHERE title = 'Inter-Process Communication'"
            ).fetchone()["id"]

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def _login(self, username: str, password: str):
        return self.client.post("/login", data={"username": username, "password": password})

    def _logout(self):
        return self.client.post("/logout")

    def test_teacher_coverage_does_not_mark_student_revision(self) -> None:
        # Teacher1 marks IPC completed in OS
        self._login("syl_teacher1", "Teacher@123")
        resp = self.client.post(
            f"/teacher/subject/{self.os_id}",
            data={
                "action": "update_coverage",
                "topic_id": str(self.ipc_topic_id),
                "status": "completed",
                "teaching_date": "2026-12-15",
                "remarks": "Covered pipes and semaphores",
            },
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Completed", resp.data)

        # Student sees teacher coverage updated, while personal revision stays 0%
        self._logout()
        self._login("syl_student1", "Student@123")
        stu_page = self.client.get(f"/student/subject/{self.os_id}")
        self.assertEqual(stu_page.status_code, 200)
        self.assertIn(b"0 of 5 topics revised by me", stu_page.data)

        # Student updates own revision checklist
        rev_resp = self.client.post(
            f"/student/revision/{self.os_id}",
            data={
                "topic_id": str(self.ipc_topic_id),
                "is_revised": "1",
                "personal_note": "Practiced producer-consumer problem",
            },
            follow_redirects=True,
        )
        self.assertIn(b"1 of 5 topics revised by me", rev_resp.data)

    def test_notes_upload_validation_and_access_control(self) -> None:
        # syl_teacher2 teaches DBMS, not OS -> 403 on OS
        self._login("syl_teacher2", "Teacher@123")
        self.assertEqual(self.client.get(f"/teacher/subject/{self.os_id}").status_code, 403)

        self._logout()
        self._login("syl_teacher1", "Teacher@123")

        # Reject fake PDF
        bad_note = self.client.post(
            f"/teacher/subject/{self.os_id}",
            data={
                "action": "upload_note",
                "topic_id": str(self.ipc_topic_id),
                "title": "Bad File",
                "note_file": (io.BytesIO(b"<html>bad</html>"), "evil.pdf"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertIn(b"do not match the selected file format", bad_note.data)

        # Accept valid PDF
        ok_note = self.client.post(
            f"/teacher/subject/{self.os_id}",
            data={
                "action": "upload_note",
                "topic_id": str(self.ipc_topic_id),
                "title": "IPC Lecture Notes",
                "note_file": (io.BytesIO(b"%PDF-1.4\n%IPC Notes\n"), "ipc_notes.pdf"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertIn(b"IPC Lecture Notes", ok_note.data)

        with self.app.app_context():
            db = get_db()
            note_id = db.execute("SELECT id FROM topic_notes LIMIT 1").fetchone()["id"]
            # Create a student NOT enrolled in OS
            from werkzeug.security import generate_password_hash
            cur = db.execute(
                "INSERT INTO users (username, full_name, email, password_hash, role) VALUES (?, ?, ?, ?, 'student')",
                ("outsider", "Outsider Student", "out@syllabussync.demo", generate_password_hash("Student@123")),
            )
            db.commit()

        # Enrolled student can download
        self._logout()
        self._login("syl_student1", "Student@123")
        dl_ok = self.client.get(f"/notes/download/{note_id}")
        self.assertEqual(dl_ok.status_code, 200)
        dl_ok.close()

        # Student cannot access teacher/admin routes
        self.assertEqual(self.client.get("/reports").status_code, 403)
        self.assertEqual(self.client.get("/admin/manage").status_code, 403)

        # Non-enrolled student blocked from downloading OS note
        self._logout()
        self._login("outsider", "Student@123")
        self.assertEqual(self.client.get(f"/notes/download/{note_id}").status_code, 403)

    def test_reports_and_admin_version_creation(self) -> None:
        self._login("hod_admin", "Admin@123")
        rep = self.client.get("/reports")
        self.assertEqual(rep.status_code, 200)
        self.assertIn(b"Pending (Not Yet Confirmed)", rep.data)
        self.assertIn(b"Topics Without Notes", rep.data)

        ver_resp = self.client.post(
            "/admin/manage",
            data={
                "action": "add_version",
                "subject_id": str(self.os_id),
                "version_label": "v2.0 (Revised)",
                "change_summary": "Updated lab topics",
            },
            follow_redirects=True,
        )
        self.assertEqual(ver_resp.status_code, 200)
        self.assertIn(b"v2.0 (Revised)", ver_resp.data)


if __name__ == "__main__":
    unittest.main()
