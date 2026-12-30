"""Real Telegram delivery with retry, rate-limit handling and block detection."""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError, TelegramRetryAfter
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.database.base import utcnow
from app.database.models import User
from app.database.models.enums import DeliveryStatus, NotificationKind
from app.repositories import SystemRepository, UserRepository

logger = logging.getLogger(__name__)


class NotificationService:
    def __init__(self, session, bot: Bot | None = None) -> None:
        self.session = session
        self.bot = bot
        self.system = SystemRepository(session)
        self.users = UserRepository(session)

    async def send_text(self, telegram_id: int, text: str, *,
                        reply_markup=None, parse_mode: str | None = "HTML") -> bool:
        """Send directly with RetryAfter handling. Returns False if chat is blocked."""
        if self.bot is None:
            return False
        for attempt in range(3):
            try:
                await self.bot.send_message(
                    telegram_id, text, parse_mode=parse_mode, reply_markup=reply_markup,
                    disable_web_page_preview=True,
                )
                return True
            except TelegramRetryAfter as exc:
                await asyncio.sleep(min(exc.retry_after, 30))
            except TelegramForbiddenError:
                await self.users.set_bot_blocked(telegram_id, True)
                return False
            except TelegramAPIError as exc:
                logger.warning("Telegram send failed to %s (attempt %s): %s", telegram_id, attempt + 1, exc)
                if attempt == 2:
                    return False
                await asyncio.sleep(1 + attempt)
        return False

    async def flush_notifications(self, limit: int = 100) -> dict[str, int]:
        """Deliver queued notifications from DB; idempotent by status transition."""
        notes = await self.system.pending_notifications(limit=limit)
        stats = {"sent": 0, "failed": 0, "skipped": 0}
        for note in notes:
            user = await self.session.get(User, note.user_id)
            if user is None or user.is_bot_blocked or not user.is_active or not user.notification_enabled:
                note.status = DeliveryStatus.SKIPPED
                stats["skipped"] += 1
                continue
            # Prevent duplicate reminder sends for the same appointment/kind/offset
            if note.kind == NotificationKind.REMINDER:
                already = await self.system.notification_count(
                    user_id=note.user_id, kind=note.kind, appointment_id=note.appointment_id
                )
                if already > 1:
                    note.status = DeliveryStatus.SKIPPED
                    stats["skipped"] += 1
                    continue
            ok = await self.send_text(user.telegram_id, note.text)
            note.status = DeliveryStatus.SENT if ok else DeliveryStatus.FAILED
            note.sent_at = utcnow()
            if not ok and not user.is_bot_blocked:
                note.error = "telegram delivery failed"
            stats["sent" if ok else "failed"] += 1
        await self.session.flush()
        return stats

    @staticmethod
    def booking_actions_keyboard(appointment_id: int) -> InlineKeyboardBuilder:
        from app.utils.security import pack_callback
        kb = InlineKeyboardBuilder()
        kb.button(text="📄 جزئیات", callback_data=pack_callback("adet", appointment_id))
        kb.button(text="🕒 تغییر زمان", callback_data=pack_callback("arsk", appointment_id))
        kb.button(text="❌ لغو رزرو", callback_data=pack_callback("acan", appointment_id))
        kb.adjust(3)
        return kb

    @staticmethod
    def upcoming_reminder_offset() -> timedelta:
        return timedelta(minutes=30)
