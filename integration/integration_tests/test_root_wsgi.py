"""End-to-end tests for root EduSphere WSGI entrypoint (Vercel + single-process mode)."""

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent


def _load_root_app_module():
    spec = importlib.util.spec_from_file_location("edusphere_root_app", ROOT_DIR / "app.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RootWSGITestCase(unittest.TestCase):
    """Verify root EduSphere WSGI app serves Portal + all 3 modules in one process."""

    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        tmp = Path(self.tmp_dir.name)
        root_mod = _load_root_app_module()

        self.app = root_mod.create_edusphere_app(
            {
                "portal": {
                    "TESTING": True,
                    "WTF_CSRF_ENABLED": False,
                    "DATABASE_PATH": str(tmp / "portal.db"),
                    "SSO_SECRET": "root-wsgi-test-sso-secret",
                },
                "academic360": {
                    "TESTING": True,
                    "WTF_CSRF_ENABLED": False,
                    "DATABASE_PATH": str(tmp / "academic360.db"),
                    "UPLOAD_FOLDER": str(tmp / "uploads_a360"),
                },
                "teachmate": {
                    "TESTING": True,
                    "WTF_CSRF_ENABLED": False,
                    "DATABASE_PATH": str(tmp / "teachmate.db"),
                },
                "syllabussync": {
                    "TESTING": True,
                    "WTF_CSRF_ENABLED": False,
                    "DATABASE_PATH": str(tmp / "syllabussync.db"),
                    "UPLOAD_FOLDER": str(tmp / "uploads_syl"),
                },
            }
        )
        # Ensure module SSO verification matches test SSO_SECRET
        self._prev_sso = os.environ.get("EDUSPHERE_SSO_SECRET")
        os.environ["EDUSPHERE_SSO_SECRET"] = "root-wsgi-test-sso-secret"
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        if self._prev_sso is None:
            os.environ.pop("EDUSPHERE_SSO_SECRET", None)
        else:
            os.environ["EDUSPHERE_SSO_SECRET"] = self._prev_sso
        self.tmp_dir.cleanup()

    def _portal_login(self, username: str, password: str):
        return self.client.post("/login", data={"username": username, "password": password}, follow_redirects=True)

    def _portal_logout(self):
        return self.client.post("/logout", follow_redirects=True)

    def test_vercel_readonly_config_does_not_crash(self) -> None:
        prev_vercel = os.environ.get("VERCEL")
        prev_secret = os.environ.get("SECRET_KEY")
        try:
            os.environ["VERCEL"] = "1"
            os.environ.pop("SECRET_KEY", None)
            cfg_spec = importlib.util.spec_from_file_location(
                "test_a360_vercel_cfg", ROOT_DIR / "website1_academic360" / "config.py"
            )
            cfg_mod = importlib.util.module_from_spec(cfg_spec)
            cfg_spec.loader.exec_module(cfg_mod)
            self.assertTrue(len(cfg_mod.Config.SECRET_KEY) >= 32)
            self.assertIn("edusphere_academic360", cfg_mod.Config.DATABASE_PATH)
        finally:
            if prev_vercel is None:
                os.environ.pop("VERCEL", None)
            else:
                os.environ["VERCEL"] = prev_vercel
            if prev_secret is not None:
                os.environ["SECRET_KEY"] = prev_secret

    def test_student_sso_into_academic360_and_syllabussync_in_process(self) -> None:
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn(b"Welcome to EduSphere", home.data)

        self._portal_login("aarav_ktu", "Student@123")

        # Open Academic360 via SSO -> Student Dashboard with all 6 subjects
        a360 = self.client.get("/open/academic360", follow_redirects=True)
        self.assertEqual(a360.status_code, 200)
        self.assertIn(b"KTU24CS001", a360.data)
        self.assertIn(b"EduSphere Portal", a360.data)
        for subj in (b"Maths", b"COA", b"OS", b"DBMS", b"Economics", b"SC"):
            self.assertIn(subj, a360.data)

        # Open Academic360 subpages through prefix
        self.assertEqual(self.client.get("/academic360/student/activities").status_code, 200)
        self.assertEqual(self.client.get("/academic360/student/corrections").status_code, 200)

        # Open SyllabusSync via SSO -> Student Syllabus Dashboard
        syl = self.client.get("/open/syllabussync", follow_redirects=True)
        self.assertEqual(syl.status_code, 200)
        self.assertIn(b"Student Syllabus Dashboard", syl.data)
        self.assertIn(b"EduSphere Portal", syl.data)

        # TeachMate blocked (403)
        self.assertEqual(self.client.get("/open/teachmate").status_code, 403)
        self.assertEqual(self.client.get("/teachmate/").status_code, 403)

    def test_teacher_and_admin_dashboards_across_all_modules(self) -> None:
        # KTU Faculty -> Academic360 Faculty Dashboard & SyllabusSync Teacher Dashboard
        self._portal_login("anitha_ktu", "Faculty@123")
        fac = self.client.get("/open/academic360", follow_redirects=True)
        self.assertEqual(fac.status_code, 200)
        self.assertIn(b"Faculty Dashboard", fac.data)

        syl_t = self.client.get("/open/syllabussync", follow_redirects=True)
        self.assertEqual(syl_t.status_code, 200)
        self.assertIn(b"Teacher Syllabus Dashboard", syl_t.data)
        self._portal_logout()

        # School Teacher -> TeachMate Teacher Dashboard
        self._portal_login("priya_school", "Teacher@123")
        tm = self.client.get("/open/teachmate", follow_redirects=True)
        self.assertEqual(tm.status_code, 200)
        self.assertIn(b"Teacher Dashboard", tm.data)
        self.assertEqual(self.client.get("/teachmate/teacher/attendance").status_code, 200)
        self._portal_logout()

        # Multi-Campus Admin -> all 3 admin dashboards
        self._portal_login("edusphere_admin", "EduSphere@123")
        self.assertIn(b"Administrator Dashboard", self.client.get("/open/academic360", follow_redirects=True).data)
        self.assertIn(b"School Administrator Dashboard", self.client.get("/open/teachmate", follow_redirects=True).data)
        self.assertIn(b"Academic Admin / HOD Dashboard", self.client.get("/open/syllabussync", follow_redirects=True).data)


if __name__ == "__main__":
    unittest.main()
