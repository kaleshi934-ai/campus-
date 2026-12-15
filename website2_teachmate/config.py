"""Configuration settings for Website 2: TeachMate."""

import os
import secrets
import tempfile
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _is_vercel_or_readonly(target_dir: Path) -> bool:
    """Return True on Vercel serverless or when target_dir is not writable."""
    if os.environ.get("VERCEL"):
        return True
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        probe = target_dir / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return False
    except OSError:
        return True


def _load_or_create_secret_key() -> str:
    """Return SECRET_KEY from environment, or store a local key safely outside source code."""
    env_key = os.environ.get("SECRET_KEY", "").strip()
    if env_key:
        return env_key

    candidates = [
        BASE_DIR / "database" / ".secret_key",
        Path(tempfile.gettempdir()) / "edusphere_secrets" / "teachmate.secret_key",
    ]
    for secret_file in candidates:
        try:
            if secret_file.exists():
                val = secret_file.read_text(encoding="utf-8").strip()
                if val:
                    return val
            if os.environ.get("VERCEL") and secret_file.parent.parent == BASE_DIR:
                continue
            secret_file.parent.mkdir(parents=True, exist_ok=True)
            generated_key = secrets.token_hex(32)
            secret_file.write_text(generated_key, encoding="utf-8")
            return generated_key
        except OSError:
            continue

    return secrets.token_hex(32)


def _resolve_db_path() -> str:
    """Return writable DATABASE_PATH (local database/ or /tmp on Vercel)."""
    env_db = os.environ.get("TEACHMATE_DATABASE_PATH", "").strip()
    if env_db:
        return env_db
    if _is_vercel_or_readonly(BASE_DIR / "database"):
        return str(Path(tempfile.gettempdir()) / "edusphere_teachmate" / "teachmate.db")
    return str(BASE_DIR / "database" / "teachmate.db")


class Config:
    """Base application configuration for TeachMate (Port 5002)."""

    SECRET_KEY = _load_or_create_secret_key()
    DATABASE_PATH = _resolve_db_path()
    PORT = int(os.environ.get("PORT", "5002"))
    DEBUG = os.environ.get("FLASK_DEBUG", "0") == "1"
    SESSION_COOKIE_NAME = "teachmate_session"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
