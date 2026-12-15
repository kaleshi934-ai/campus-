"""Integration tests for EduSphere Portal: workspace scoping, role isolation, SSO tokens, and logout."""

import sys
import tempfile
import unittest
from pathlib import Path

INTEGRATION_DIR = Path(__file__).resolve().parent.parent
PORTAL_DIR = INTEGRATION_DIR / "portal"
SHARED_DIR = INTEGRATION_DIR / "shared_components"

for p in (PORTAL_DIR, SHARED_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from app import create_app
from sso_helper import create_sso_token, verify_sso_token


class EduSphereIntegrationTestCase(unittest.TestCase):
    """Verify EduSphere portal authentication, module isolation, and SSO token handling."""

    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.app = create_app(
            {
                "TESTING": True,
                "WTF_CSRF_ENABLED": False,
                "DATABASE_PATH": str(Path(self.tmp_dir.name) / "test_portal.db"),
                "SSO_SECRET": "test-integration-secret-key",
            }
        )
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def _login(self, username: str, password: str):
        return self.client.post("/login", data={"username": username, "password": password})

    def _logout(self):
        return self.client.post("/logout")

    def test_landing_page_and_ktu_student_isolation(self) -> None:
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn(b"Welcome to EduSphere", home.data)

        self._login("aarav_ktu", "Student@123")
        ws = self.client.get("/workspaces")
        self.assertEqual(ws.status_code, 200)
        self.assertIn(b"KTU Academic360", ws.data)
        self.assertIn(b"SyllabusSync", ws.data)
        self.assertNotIn(b"Open TeachMate", ws.data)

        # KTU student must be blocked from TeachMate (403)
        self.assertEqual(self.client.get("/open/teachmate").status_code, 403)
        self.assertEqual(self.client.get("/teachmate/").status_code, 403)

    def test_school_teacher_isolation_and_role_preservation(self) -> None:
        self._login("priya_school", "Teacher@123")
        ws = self.client.get("/workspaces")
        self.assertEqual(ws.status_code, 200)
        self.assertIn(b"TeachMate", ws.data)
        self.assertNotIn(b"Open KTU Academic360", ws.data)
        self.assertNotIn(b"Open SyllabusSync", ws.data)

        # School teacher must be blocked from KTU Academic360 & SyllabusSync (403)
        self.assertEqual(self.client.get("/open/academic360").status_code, 403)
        self.assertEqual(self.client.get("/academic360/").status_code, 403)
        self.assertEqual(self.client.get("/open/syllabussync").status_code, 403)

        # Authorized module generates signed SSO token redirect
        open_tm = self.client.get("/open/teachmate", follow_redirects=False)
        self.assertEqual(open_tm.status_code, 302)
        self.assertIn("/teachmate/sso?token=", open_tm.headers["Location"])

    def test_sso_token_signing_and_tamper_rejection(self) -> None:
        token = create_sso_token("test-integration-secret-key", "academic360", "KTU24CS001", "student")
        valid = verify_sso_token("test-integration-secret-key", token, "academic360")
        self.assertIsNotNone(valid)
        self.assertEqual(valid["target_username"], "KTU24CS001")

        # Wrong module or tampered token rejected
        self.assertIsNone(verify_sso_token("test-integration-secret-key", token, "teachmate"))
        self.assertIsNone(verify_sso_token("test-integration-secret-key", token + "tampered", "academic360"))

    def test_logout_clears_portal_and_module_cookies(self) -> None:
        self._login("edusphere_admin", "EduSphere@123")
        acc = self.client.get("/account")
        self.assertEqual(acc.status_code, 200)
        self.assertIn(b"KTU Academic360", acc.data)
        self.assertIn(b"TeachMate", acc.data)
        self.assertIn(b"SyllabusSync", acc.data)

        out = self.client.post("/logout", follow_redirects=False)
        self.assertEqual(out.status_code, 302)
        set_cookies = "\n".join(out.headers.getlist("Set-Cookie"))
        self.assertIn("academic360_session=", set_cookies)
        self.assertIn("teachmate_session=", set_cookies)
        self.assertIn("syllabussync_session=", set_cookies)


if __name__ == "__main__":
    unittest.main()
