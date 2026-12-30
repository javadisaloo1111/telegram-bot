"""Central error middleware: no crashes, no tracebacks to users, logged & alerted."""
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from app.database import Database
from app.localization import t
from app.logging_config import new_request_id, sanitize
from app.repositories import SystemRepository, UserRepository
from app.services.exceptions import DomainError
from app.utils.text import split_message

logger = logging.getLogger(__name__)


class ErrorMiddleware(BaseMiddleware):
    def __init__(self, db: Database) -> None:
        self.db = db

    async def __call__(
        self, handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject, data: dict[str, Any],
    ) -> Any:
        rid = new_request_id()
        inner = getattr(event, "event", event)
        try:
            return await handler(event, data)
        except DomainError as exc:
            text = exc.user_message
            if isinstance(inner, CallbackQuery):
                await inner.answer(text[:200], show_alert=len(text) > 180)
            elif isinstance(inner, Message):
                await inner.answer(text)
            return None
        except Exception as exc:
            logger.exception("Unhandled error (%s): %s", rid, sanitize(str(exc)))
            async with self.db.session() as session:
                await SystemRepository(session).log_error(
                    level="ERROR", module=type(event).__name__,
                    message=sanitize(f"{type(exc).__name__}: {exc}")[:4000],
                    request_id=rid, status="handled", exception_type=type(exc).__name__,
                )
                admins = await UserRepository(session).admins()
                alert = (f"🔴 خطای سامانه (شناسه {rid})\nماژول: {type(event).__name__}\n"
                         f"نوع: {type(exc).__name__}\nپیام: {sanitize(str(exc))[:500]}")
                for admin in admins:
                    try:
                        for chunk in split_message(alert):
                            await event.bot.send_message(admin.telegram_id, chunk)
                    except Exception:
                        pass
            friendly = t("error_generic")
            try:
                if isinstance(inner, CallbackQuery):
                    await inner.answer(friendly, show_alert=True)
                elif isinstance(inner, Message):
                    await inner.answer(friendly)
            except Exception:
                pass
            return None
