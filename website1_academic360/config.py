"""Configuration settings for KTU Academic360."""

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
        Path(tempfile.gettempdir()) / "edusphere_secrets" / "academic360.secret_key",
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


def _resolve_storage_paths() -> tuple[str, str]:
    """Return writable DATABASE_PATH and UPLOAD_FOLDER (local folder or /tmp on Vercel)."""
    env_db = os.environ.get("ACADEMIC360_DATABASE_PATH", "").strip()
    env_up = os.environ.get("ACADEMIC360_UPLOAD_FOLDER", "").strip()

    if _is_vercel_or_readonly(BASE_DIR / "database"):
        tmp_base = Path(tempfile.gettempdir()) / "edusphere_academic360"
        db_path = env_db or str(tmp_base / "academic360.db")
        up_path = env_up or str(tmp_base / "uploads")
        return db_path, up_path

    db_path = env_db or str(BASE_DIR / "database" / "academic360.db")
    up_path = env_up or str(BASE_DIR / "uploads")
    return db_path, up_path


_DB_PATH, _UP_PATH = _resolve_storage_paths()


class Config:
    """Base application configuration."""

    SECRET_KEY = _load_or_create_secret_key()
    DATABASE_PATH = _DB_PATH
    UPLOAD_FOLDER = _UP_PATH
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB upload limit
    PORT = int(os.environ.get("PORT", "5001"))
    DEBUG = os.environ.get("FLASK_DEBUG", "0") == "1"
    SESSION_COOKIE_NAME = "academic360_session"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
