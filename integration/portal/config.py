"""Configuration settings for the integrated EduSphere Portal (Port 5000)."""

import os
import secrets
import tempfile
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _is_vercel_or_readonly(target_dir: Path) -> bool:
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


def _load_or_create_key(env_name: str, filename: str) -> str:
    env_val = os.environ.get(env_name, "").strip()
    if env_val:
        return env_val

    candidates = [
        BASE_DIR / "database" / filename,
        Path(tempfile.gettempdir()) / "edusphere_secrets" / f"portal_{filename}",
    ]
    for key_file in candidates:
        try:
            if key_file.exists():
                val = key_file.read_text(encoding="utf-8").strip()
                if val:
                    return val
            if os.environ.get("VERCEL") and key_file.parent.parent == BASE_DIR:
                continue
            key_file.parent.mkdir(parents=True, exist_ok=True)
            generated = secrets.token_hex(32)
            key_file.write_text(generated, encoding="utf-8")
            return generated
        except OSError:
            continue

    return secrets.token_hex(32)


def _resolve_db_path() -> str:
    env_db = os.environ.get("PORTAL_DATABASE_PATH", "").strip()
    if env_db:
        return env_db
    if _is_vercel_or_readonly(BASE_DIR / "database"):
        return str(Path(tempfile.gettempdir()) / "edusphere_portal" / "edusphere_portal.db")
    return str(BASE_DIR / "database" / "edusphere_portal.db")


class Config:
    """EduSphere Portal configuration."""

    SECRET_KEY = _load_or_create_key("SECRET_KEY", ".secret_key")
    SSO_SECRET = _load_or_create_key("EDUSPHERE_SSO_SECRET", ".sso_secret")
    DATABASE_PATH = _resolve_db_path()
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
