"""Configuration settings for Website 3: SyllabusSync (Standalone Port 5003)."""

import os
import secrets
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _load_or_create_secret_key() -> str:
    """Return SECRET_KEY from environment, or store a local generated key outside source code."""
    env_key = os.environ.get("SECRET_KEY", "").strip()
    if env_key:
        return env_key

    secret_file = BASE_DIR / "database" / ".secret_key"
    secret_file.parent.mkdir(parents=True, exist_ok=True)
    if secret_file.exists():
        return secret_file.read_text(encoding="utf-8").strip()

    generated_key = secrets.token_hex(32)
    secret_file.write_text(generated_key, encoding="utf-8")
    return generated_key


class Config:
    """Base application configuration for SyllabusSync."""

    SECRET_KEY = _load_or_create_secret_key()
    DATABASE_PATH = str(BASE_DIR / "database" / "syllabussync.db")
    UPLOAD_FOLDER = str(BASE_DIR / "uploads")
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024  # 10 MB lecture notes upload limit
    PORT = int(os.environ.get("PORT", "5003"))
    DEBUG = os.environ.get("FLASK_DEBUG", "0") == "1"
    SESSION_COOKIE_NAME = "syllabussync_session"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
