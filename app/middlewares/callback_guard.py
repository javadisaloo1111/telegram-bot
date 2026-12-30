"""Reject tampered or forged callback data before any handler runs."""
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, TelegramObject

from app.localization import t
from app.logging_config import new_request_id
from app.utils.security import verify_callback


class CallbackSignatureMiddleware(BaseMiddleware):
    async def __call__(
        self, handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject, data: dict[str, Any],
    ) -> Any:
        inner = getattr(event, "event", event)
        if isinstance(inner, CallbackQuery) and not verify_callback(inner.data or ""):
            logger = logging.getLogger(__name__)
            logger.warning("Rejected invalid callback payload from user %s (request %s)",
                           inner.from_user.id if inner.from_user else "?", new_request_id())
            await inner.answer(t("error_callback"), show_alert=False)
            return None
        return await handler(event, data)
