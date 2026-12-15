"""Tests for TeachMate Phase 2: absences, vacant periods, ranking, volunteers, approvals, and anti-double-booking."""

import sys
import tempfile
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from allocation_engine import evaluate_candidates_for_vacancy
from app import create_app
from database.db import get_db


class TeachMateSubstitutionsTestCase(unittest.TestCase):
    """Verify absence detection, rule-based eligibility, volunteers, and no double-booking."""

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

        with self.app.app_context():
            db = get_db()
            self.t1_id = db.execute("SELECT id FROM users WHERE username = 'teacher1'").fetchone()["id"]
            self.t2_id = db.execute("SELECT id FROM users WHERE username = 'teacher2'").fetchone()["id"]
            self.t3_id = db.execute("SELECT id FROM users WHERE username = 'teacher3'").fetchone()["id"]
            self.t4_id = db.execute("SELECT id FROM users WHERE username = 'teacher4'").fetchone()["id"]

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def _login(self, username: str, password: str):
        return self.client.post("/login", data={"username": username, "password": password})

    def _logout(self):
        return self.client.post("/logout")

    def test_absence_creates_vacancies_and_volunteer_does_not_auto_assign(self) -> None:
        # 2026-12-14 is Monday (day 1): teacher1 teaches Period 1 (Grade 8A MATH) and Period 2 (Grade 10A MATH)
        self._login("teacher1", "Teacher@123")
        resp = self.client.post(
            "/teacher/attendance",
            data={
                "attendance_date": "2026-12-14",
                "status": "full_day_absent",
                "reason": "Medical leave",
            },
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"2 vacant period(s) identified", resp.data)

        with self.app.app_context():
            db = get_db()
            vacancies = db.execute(
                "SELECT * FROM vacant_periods WHERE vacancy_date = '2026-12-14' ORDER BY period_number"
            ).fetchall()
            self.assertEqual(len(vacancies), 2)
            p1_vac_id = vacancies[0]["id"]

            # Evaluate Period 1 (Grade 8A MATH):
            # teacher4 is free & MATH-eligible; teacher2 is free but NOT MATH-eligible; teacher3 is busy in P1
            ev = evaluate_candidates_for_vacancy(db, p1_vac_id)
            eligible_ids = [c["teacher"]["id"] for c in ev["eligible"]]
            self.assertIn(self.t4_id, eligible_ids)
            self.assertNotIn(self.t2_id, eligible_ids)
            self.assertNotIn(self.t3_id, eligible_ids)

        # teacher2 (not MATH eligible) cannot volunteer
        self._logout()
        self._login("teacher2", "Teacher@123")
        bad_vol = self.client.post(
            "/teacher/vacancies",
            data={"vacancy_id": str(p1_vac_id), "action": "volunteer"},
            follow_redirects=True,
        )
        self.assertIn(b"not eligible to volunteer", bad_vol.data)

        # teacher4 volunteers -> vacancy stays open until admin approves
        self._logout()
        self._login("teacher4", "Teacher@123")
        vol_resp = self.client.post(
            "/teacher/vacancies",
            data={"vacancy_id": str(p1_vac_id), "action": "volunteer", "note": "Happy to cover Math"},
            follow_redirects=True,
        )
        self.assertIn(b"Waiting for administrator approval", vol_resp.data)

        with self.app.app_context():
            status = get_db().execute("SELECT status FROM vacant_periods WHERE id = ?", (p1_vac_id,)).fetchone()["status"]
            self.assertEqual(status, "open")

        # Admin approves teacher4
        self._logout()
        self._login("school_admin", "Admin@123")
        app_resp = self.client.post(
            "/admin/allocations",
            data={"vacancy_id": str(p1_vac_id), "teacher_id": str(self.t4_id)},
            follow_redirects=True,
        )
        self.assertIn(b"Substitute teacher assignment approved", app_resp.data)

        # teacher4 sees assignment in history and workload
        self._logout()
        self._login("teacher4", "Teacher@123")
        hist = self.client.get("/teacher/history")
        self.assertIn(b"Grade 8A", hist.data)
        wk = self.client.get("/teacher/workload?start_date=2026-12-14&end_date=2026-12-18")
        self.assertEqual(wk.status_code, 200)

    def test_simultaneous_absences_prevent_double_booking_even_on_override(self) -> None:
        # Both teacher1 and teacher3 are absent on Monday 2026-12-14 -> both have Period 1 classes!
        self._login("teacher1", "Teacher@123")
        self.client.post(
            "/teacher/attendance",
            data={"attendance_date": "2026-12-14", "status": "period_absent", "absent_periods": ["1"]},
        )
        self._logout()

        self._login("teacher3", "Teacher@123")
        self.client.post(
            "/teacher/attendance",
            data={"attendance_date": "2026-12-14", "status": "period_absent", "absent_periods": ["1"]},
        )
        self._logout()

        with self.app.app_context():
            db = get_db()
            vacs = db.execute(
                "SELECT id, absent_teacher_id FROM vacant_periods WHERE vacancy_date = '2026-12-14' AND period_number = 1"
            ).fetchall()
            self.assertEqual(len(vacs), 2)
            v_math = next(v["id"] for v in vacs if v["absent_teacher_id"] == self.t1_id)
            v_eng = next(v["id"] for v in vacs if v["absent_teacher_id"] == self.t3_id)

        # Admin assigns teacher4 to v_math at Period 1
        self._login("school_admin", "Admin@123")
        self.client.post(
            "/admin/allocations",
            data={"vacancy_id": str(v_math), "teacher_id": str(self.t4_id)},
            follow_redirects=True,
        )

        # Attempting to also assign teacher4 to v_eng at the SAME date & Period 1 (even via override!) MUST be blocked
        double_book = self.client.post(
            "/admin/allocations",
            data={
                "vacancy_id": str(v_eng),
                "teacher_id": str(self.t4_id),
                "is_override": "1",
                "override_reason": "Trying double book",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Conflict blocked", double_book.data)

        # Admin can override to assign free teacher2 (with reason), and view report
        ok_override = self.client.post(
            "/admin/allocations",
            data={
                "vacancy_id": str(v_eng),
                "teacher_id": str(self.t2_id),
                "is_override": "1",
                "override_reason": "No English specialist free in Period 1",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Substitute teacher assignment approved", ok_override.data)

        rep = self.client.get("/admin/reports?start_date=2026-12-14&end_date=2026-12-18")
        self.assertEqual(rep.status_code, 200)
        self.assertIn(b"No English specialist free in Period 1", rep.data)


if __name__ == "__main__":
    unittest.main()
