"""Configuration settings for the integrated EduSphere Portal (Port 5000)."""

import os
import secrets
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _load_or_create_key(env_name: str, filename: str) -> str:
    env_val = os.environ.get(env_name, "").strip()
    if env_val:
        return env_val
    key_file = BASE_DIR / "database" / filename
    key_file.parent.mkdir(parents=True, exist_ok=True)
    if key_file.exists():
        return key_file.read_text(encoding="utf-8").strip()
    generated = secrets.token_hex(32)
    key_file.write_text(generated, encoding="utf-8")
    return generated


class Config:
    """EduSphere Portal configuration."""

    SECRET_KEY = _load_or_create_key("SECRET_KEY", ".secret_key")
    SSO_SECRET = _load_or_create_key("EDUSPHERE_SSO_SECRET", ".sso_secret")
    DATABASE_PATH = str(BASE_DIR / "database" / "edusphere_portal.db")
    PORT = int(os.environ.get("PORT", "5000"))
    DEBUG = os.environ.get("FLASK_DEBUG", "0") == "1"
    SESSION_COOKIE_NAME = "edusphere_portal_session"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    MODULE_BACKENDS = {
        "academic360": os.environ.get("ACADEMIC360_URL", "http://127.0.0.1:5001"),
        "teachmate": os.environ.get("TEACHMATE_URL", "http://127.0.0.1:5002"),
        "syllabussync": os.environ.get("SYLLABUSSYNC_URL", "http://127.0.0.1:5003"),
    }
