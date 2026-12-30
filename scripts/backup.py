"""Create a consistent database backup (pg_dump for PostgreSQL, sqlite3 backup for SQLite)."""
from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings


async def main() -> None:
    url = get_settings().async_database_url
    out_dir = Path(os.environ.get("BACKUP_DIR", "backups"))
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    if url.startswith("sqlite"):
        src = Path(url.split(":///")[-1])
        dest = out_dir / f"booking_{stamp}.sqlite3"
        import sqlite3
        conn = sqlite3.connect(src)
        target = sqlite3.connect(dest)
        conn.backup(target)
        target.close()
        conn.close()
        print(f"SQLite backup saved: {dest}")
    else:
        parsed = urlparse(url)
        dest = out_dir / f"booking_{stamp}.sql"
        env = os.environ.copy()
        if parsed.password:
            env["PGPASSWORD"] = parsed.password
        cmd = [
            "pg_dump", "-h", parsed.hostname or "localhost",
            "-p", str(parsed.port or 5432),
            "-U", parsed.username or "booking",
            "-d", parsed.path.lstrip("/"),
            "-Fc", "-f", str(dest),
        ]
        subprocess.run(cmd, env=env, check=True)
        print(f"PostgreSQL custom-format backup saved: {dest}")


if __name__ == "__main__":
    asyncio.run(main())
