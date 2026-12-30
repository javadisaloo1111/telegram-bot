"""Per-update database session with transactional commit / rollback."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from app.database import Database
from app.services.exceptions import DomainError


class DatabaseMiddleware(BaseMiddleware):
    def __init__(self, db: Database) -> None:
        self.db = db

    async def __call__(
        self, handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject, data: dict[str, Any],
    ) -> Any:
        async with self.db.session() as session:
            data["session"] = session
            try:
                result = await handler(event, data)
                if not isinstance(result, DomainError):
                    await session.commit()
                return result
            except Exception:
                await session.rollback()
                raise
