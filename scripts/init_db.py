"""Apply Alembic migrations and seed default categories / global settings."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from alembic import command
from alembic.config import Config

from app.config import get_settings
from app.database import Database
from app.logging_config import configure_logging
from app.services import BusinessService, SettingsService


async def seed() -> None:
    db = Database(get_settings().async_database_url)
    async with db.session() as session:
        await SettingsService(session).get()
        created = await BusinessService(session).seed_categories()
        await session.commit()
        print(f"Schema ready. Seeded {created} default categories.")
    await db.dispose()


def main() -> None:
    configure_logging(get_settings().log_level, get_settings().log_dir)
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", get_settings().async_database_url)
    command.upgrade(cfg, "head")
    asyncio.run(seed())


if __name__ == "__main__":
    main()
