"""Restore a database backup created by scripts/backup.py."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings


def main(backup_path: Path) -> None:
    url = get_settings().async_database_url
    if not backup_path.exists():
        raise SystemExit(f"Backup not found: {backup_path}")
    if url.startswith("sqlite"):
        dest = Path(url.split(":///")[-1])
        shutil = __import__("shutil")
        shutil.copy2(backup_path, dest)
        print(f"Restored SQLite database to {dest}")
    else:
        parsed = urlparse(url)
        env = os.environ.copy()
        if parsed.password:
            env["PGPASSWORD"] = parsed.password
        subprocess.run([
            "pg_restore", "--clean", "--if-exists", "--no-owner",
            "-h", parsed.hostname or "localhost", "-p", str(parsed.port or 5432),
            "-U", parsed.username or "booking", "-d", parsed.path.lstrip("/"),
            str(backup_path),
        ], env=env, check=True)
        print("PostgreSQL restore completed.")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python scripts/restore.py <backup-file>")
    main(Path(sys.argv[1]))
