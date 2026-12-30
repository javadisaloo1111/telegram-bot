"""Resolve Telegram user, enforce numeric-ID admin auth, block status and maintenance."""
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from app.config import get_settings
from app.services.access import AccessService
from app.services.settings_service import SettingsService
from app.services.user_service import UserService

logger = logging.getLogger(__name__)

ADMIN_COMMANDS = frozenset({
    "/admin", "/stats", "/users", "/businesses", "/allbookings",
    "/settings", "/broadcast", "/logs",
})


class UserMiddleware(BaseMiddleware):
    async def __call__(
        self, handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject, data: dict[str, Any],
    ) -> Any:
        session = data.get("session")
        inner = getattr(event, "event", event)  # dp.update outer middleware receives Update
        from_user = getattr(inner, "from_user", None)
        if session is None or from_user is None:
            return await handler(event, data)
        service = UserService(session)
        user, created = await service.register_from_telegram(
            from_user.id, username=from_user.username,
            first_name=from_user.first_name, last_name=from_user.last_name,
            language_code=from_user.language_code or get_settings().default_locale,
        )
        is_admin = await AccessService(session, user).is_super_admin(user)
        data["user"] = user
        data["is_super_admin"] = is_admin
        data["locale"] = user.language_code or "fa"
        data["global_settings"] = await SettingsService(session, user).get()

        if not user.is_active:
            if isinstance(inner, (Message, CallbackQuery)):
                try:
                    if isinstance(inner, CallbackQuery):
                        await inner.answer("حساب شما مسدود است.", show_alert=True)
                    else:
                        await inner.answer("⛔ حساب کاربری شما مسدود شده است.")
                except Exception:
                    pass
            return None

        if data["global_settings"].maintenance_mode and not is_admin:
            if isinstance(inner, (Message, CallbackQuery)):
                try:
                    if isinstance(inner, CallbackQuery):
                        await inner.answer("سامانه در حال تعمیر است.", show_alert=True)
                    else:
                        await inner.answer("⛔ سامانه در حال تعمیر و نگهداری است. به زودی بازگشتیم.")
                except Exception:
                    pass
            return None

        if isinstance(inner, Message) and inner.text:
            command = inner.text.strip().split()[0].split("@")[0].lower()
            if command in ADMIN_COMMANDS and not is_admin:
                await inner.answer("⛔ دسترسی به دستورات مدیریتی مجاز نیست.")
                return None
        return await handler(event, data)
