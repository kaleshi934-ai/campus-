"""Beginner-friendly SQLite database backup and restore utility for KTU Academic360."""

import argparse
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "database" / "academic360.db"
BACKUP_DIR = BASE_DIR / "database" / "backups"


def create_backup() -> Path:
    """Create a timestamped SQLite backup inside database/backups/."""
    if not DB_PATH.exists():
        raise FileNotFoundError(f"Database not found at {DB_PATH}. Start the app once to initialize it.")

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = BACKUP_DIR / f"academic360_backup_{timestamp}.db"

    with sqlite3.connect(DB_PATH) as src, sqlite3.connect(backup_path) as dst:
        src.backup(dst)

    return backup_path


def restore_backup(backup_file: str) -> Path:
    """Restore academic360.db from a backup file (saves a pre-restore copy first)."""
    src_path = Path(backup_file)
    if not src_path.exists():
        raise FileNotFoundError(f"Backup file not found: {src_path}")

    if DB_PATH.exists():
        create_backup()

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_path, DB_PATH)
    return DB_PATH


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Backup or restore the Academic360 SQLite database.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("backup", help="Create a timestamped backup")
    restore_cmd = subparsers.add_parser("restore", help="Restore from a backup file")
    restore_cmd.add_argument("file", help="Path to the .db backup file")

    args = parser.parse_args()
    if args.command == "backup":
        path = create_backup()
        print(f"Backup created successfully: {path}")
    elif args.command == "restore":
        path = restore_backup(args.file)
        print(f"Database restored successfully to: {path}")
