"""Smoke tests for Website 2: TeachMate."""

import sys
import tempfile
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from app import create_app


class TeachMateSmokeTestCase(unittest.TestCase):
    """Verify TeachMate starts and renders its standalone home page."""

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

    def test_home_page_returns_200(self) -> None:
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Welcome to TeachMate", resp.data)


if __name__ == "__main__":
    unittest.main()
