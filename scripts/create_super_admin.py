"""Bootstrap super-admin access by numeric Telegram User ID (never by username)."""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings
from app.database import Database
from app.database.models import AdminUser
from app.repositories import UserRepository
from app.services.audit_service import AuditService


async def main(telegram_id: int, note: str | None) -> None:
    if telegram_id <= 0:
        raise SystemExit("Telegram ID must be a positive integer.")
    if telegram_id in get_settings().admin_ids:
        print(f"Telegram ID {telegram_id} is already a root super admin via SUPER_ADMIN_IDS.")
        return
    db = Database()
    async with db.session() as session:
        users = UserRepository(session)
        user, _ = await users.get_or_create(telegram_id=telegram_id, first_name="Admin")
        existing = await session.get(AdminUser, user.id)
        if existing is None:
            session.add(AdminUser(user_id=user.id, telegram_id=telegram_id, is_active=True, note=note))
            await session.flush()
            await AuditService(session).record(
                actor=user, action="admin.grant_cli", entity_type="user",
                entity_id=user.id, details={"telegram_id": telegram_id},
            )
            await session.commit()
            print(f"Granted super-admin access to Telegram ID: {telegram_id}")
        else:
            print(f"Telegram ID {telegram_id} already has an admin record.")
    await db.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Grant super admin by numeric Telegram User ID")
    parser.add_argument("telegram_id", type=int, help="Numeric Telegram User ID")
    parser.add_argument("--note", default=None, help="Optional admin note")
    args = parser.parse_args()
    asyncio.run(main(args.telegram_id, args.note))
