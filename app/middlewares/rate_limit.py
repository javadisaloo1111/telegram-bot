"""Per-user flood / spam protection backed by Redis (or in-memory fallback)."""
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from app.cache import Cache
from app.config import get_settings
from app.localization import t

logger = logging.getLogger(__name__)


class RateLimitMiddleware(BaseMiddleware):
    def __init__(self, cache: Cache) -> None:
        self.cache = cache

    async def __call__(
        self, handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject, data: dict[str, Any],
    ) -> Any:
        inner = getattr(event, "event", event)
        from_user = getattr(inner, "from_user", None)
        if from_user is None:
            return await handler(event, data)
        settings = get_settings()
        is_admin = bool(data.get("is_super_admin"))
        limit = int(settings.rate_limit_burst * (3 if is_admin else 1))
        allowed = await self.cache.rate_limit(
            f"rl:{from_user.id}", max_calls=limit, window=settings.rate_limit_per_second
        )
        if not allowed:
            logger.info("Rate limit triggered for telegram_id=%s", from_user.id)
            if isinstance(inner, CallbackQuery):
                await inner.answer(t("rate_limited"), show_alert=False)
            elif isinstance(inner, Message):
                await inner.answer(t("rate_limited"))
            return None
        return await handler(event, data)
