"""Consent-aware broadcast campaigns with rate limiting, retry and stop control."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import distinct, select

from app.config import get_settings
from app.database.base import utcnow
from app.database.models import (
    Appointment,
    BroadcastCampaign,
    BroadcastRecipient,
    CustomerProfile,
    User,
)
from app.database.models.enums import (
    BroadcastAudience,
    BusinessStatus,
    CampaignStatus,
    RecipientStatus,
    UserRole,
)
from app.repositories import BusinessRepository, SystemRepository, UserRepository
from app.services.access import AccessService
from app.services.audit_service import AuditService
from app.services.exceptions import AccessDeniedError, NotFoundError, ValidationError

logger = logging.getLogger(__name__)


def _keyboard_from_json(data: dict[str, Any] | None) -> InlineKeyboardMarkup | None:
    if not data or not data.get("inline_keyboard"):
        return None
    rows = []
    for row in data["inline_keyboard"]:
        buttons = []
        for btn in row:
            buttons.append(InlineKeyboardButton(
                text=btn["text"],
                url=btn.get("url"),
                callback_data=btn.get("callback_data"),
            ))
        rows.append(buttons)
    return InlineKeyboardMarkup(inline_keyboard=rows)


class BroadcastService:
    def __init__(self, session, actor: User | None = None, bot: Bot | None = None) -> None:
        self.session = session
        self.actor = actor
        self.bot = bot
        self.system = SystemRepository(session)
        self.users = UserRepository(session)
        self.biz = BusinessRepository(session)
        self.access = AccessService(session, actor)
        self.audit = AuditService(session)

    async def resolve_recipients(
        self, audience: BroadcastAudience, *, filter_json: dict[str, Any] | None = None,
        business_id: int | None = None,
    ) -> list[User]:
        f = filter_json or {}
        stmt = select(User).where(
            User.deleted_at.is_(None), User.is_active.is_(True),
            User.is_bot_blocked.is_(False), User.notification_enabled.is_(True),
            User.marketing_consent.is_(True),
        )
        if audience == BroadcastAudience.USER:
            uid = int(f["user_id"])
            return list((await self.session.execute(stmt.where(User.id == uid))).scalars())
        if audience == BroadcastAudience.CUSTOMERS:
            stmt = stmt.join(UserRole, UserRole.user_id == User.id).where(
                UserRole.role == UserRole.CUSTOMER
            )
        elif audience == BroadcastAudience.OWNERS:
            stmt = stmt.join(UserRole, UserRole.user_id == User.id).where(
                UserRole.role == UserRole.BUSINESS_OWNER
            )
        elif audience in (BroadcastAudience.ACTIVE_BUSINESSES, BroadcastAudience.INACTIVE_BUSINESSES,
                          BroadcastAudience.CATEGORY, BroadcastAudience.CITY):
            status = (BusinessStatus.ACTIVE if audience == BroadcastAudience.ACTIVE_BUSINESSES
                      else BusinessStatus.INACTIVE if audience == BroadcastAudience.INACTIVE_BUSINESSES else None)
            biz = await self.biz.list(status=status, city=f.get("city"),
                                      category_id=f.get("category_id"), limit=10000)
            owner_ids = {b.owner_user_id for b in biz}
            if audience == BroadcastAudience.CITY and f.get("city") and not owner_ids:
                # City users who opted in even if they don't own a business
                stmt = stmt.where(User.city == f["city"]) if hasattr(User, "city") else stmt.where(User.id.in_([]))
            else:
                stmt = stmt.where(User.id.in_(owner_ids))
        elif audience in (BroadcastAudience.BUSINESS, BroadcastAudience.BUSINESS_CUSTOMERS):
            if not business_id:
                raise ValidationError("برای این گیرندگان باید کسب‌وکار مشخص شود.")
            uids = set((await self.session.execute(
                select(distinct(Appointment.user_id)).where(
                    Appointment.business_id == business_id, Appointment.user_id.is_not(None)
                )
            )).scalars())
            profile_uids = set((await self.session.execute(
                select(distinct(CustomerProfile.user_id)).where(
                    CustomerProfile.business_id == business_id, CustomerProfile.user_id.is_not(None)
                )
            )).scalars())
            stmt = stmt.where(User.id.in_(uids | profile_uids))
        elif audience != BroadcastAudience.ALL:
            raise ValidationError("گیرندگان نامعتبرند.")
        return list((await self.session.execute(stmt)).scalars().unique())

    async def create_campaign(
        self, *, audience: BroadcastAudience, text: str | None = None,
        photo_file_id: str | None = None, video_file_id: str | None = None,
        document_file_id: str | None = None, caption: str | None = None,
        inline_keyboard_json: dict[str, Any] | None = None,
        filter_json: dict[str, Any] | None = None, business_id: int | None = None,
    ) -> tuple[BroadcastCampaign, int]:
        settings = await self.system.settings()
        if not settings.broadcast_enabled:
            raise ValidationError("ارسال پیام همگانی غیرفعال است.")
        is_admin = await self.access.is_super_admin(self.actor)
        if not is_admin:
            if not settings.business_broadcast_enabled or self.actor is None:
                raise AccessDeniedError("اجازه ارسال پیام همگانی را ندارید.")
            if not business_id or not await self.access.is_business_owner(business_id, self.actor):
                raise AccessDeniedError("فقط می‌توانید برای مشتریان کسب‌وکار خود پیام ارسال کنید.")
            audience = BroadcastAudience.BUSINESS_CUSTOMERS
        if not any([text, caption, photo_file_id, video_file_id, document_file_id]):
            raise ValidationError("متن یا رسانه پیام الزامی است.")
        recipients = await self.resolve_recipients(audience, filter_json=filter_json, business_id=business_id)
        campaign = BroadcastCampaign(
            created_by_user_id=self.actor.id if self.actor else None,
            business_id=business_id, audience=audience, filter_json=filter_json,
            text=text[:4000] if text else None, photo_file_id=photo_file_id,
            video_file_id=video_file_id, document_file_id=document_file_id,
            caption=caption[:4000] if caption else None,
            inline_keyboard_json=inline_keyboard_json,
            status=CampaignStatus.RUNNING, total_count=len(recipients), started_at=utcnow(),
        )
        self.session.add(campaign)
        await self.session.flush()
        for user in recipients:
            self.session.add(BroadcastRecipient(
                campaign_id=campaign.id, user_id=user.id, telegram_id=user.telegram_id,
                status=RecipientStatus.PENDING,
            ))
        await self.session.flush()
        await self.audit.record(actor=self.actor, action="broadcast.create", entity_type="broadcast",
                                entity_id=campaign.id, business_id=business_id,
                                details={"audience": audience.value, "count": len(recipients)})
        return campaign, len(recipients)

    async def stop_campaign(self, campaign_id: int) -> BroadcastCampaign:
        await self.access.require_super_admin()
        campaign = await self.system.campaign(campaign_id)
        if not campaign:
            raise NotFoundError("کمپین یافت نشد.")
        campaign.status = CampaignStatus.STOPPED
        campaign.finished_at = utcnow()
        await self.session.flush()
        await self.audit.record(actor=self.actor, action="broadcast.stop", entity_type="broadcast",
                                entity_id=campaign_id)
        return campaign

    async def _deliver(self, campaign: BroadcastCampaign, recipient: BroadcastRecipient) -> bool:
        if self.bot is None:
            return False
        markup = _keyboard_from_json(campaign.inline_keyboard_json)
        caption = campaign.caption or campaign.text
        for attempt in range(3):
            try:
                if campaign.photo_file_id:
                    await self.bot.send_photo(
                        recipient.telegram_id, campaign.photo_file_id,
                        caption=caption, parse_mode="HTML", reply_markup=markup,
                    )
                elif campaign.video_file_id:
                    await self.bot.send_video(
                        recipient.telegram_id, campaign.video_file_id,
                        caption=caption, parse_mode="HTML", reply_markup=markup,
                    )
                elif campaign.document_file_id:
                    await self.bot.send_document(
                        recipient.telegram_id, campaign.document_file_id,
                        caption=caption, parse_mode="HTML", reply_markup=markup,
                    )
                else:
                    await self.bot.send_message(
                        recipient.telegram_id, campaign.text or "", parse_mode="HTML",
                        reply_markup=markup, disable_web_page_preview=True,
                    )
                return True
            except TelegramRetryAfter as exc:
                await asyncio.sleep(min(float(exc.retry_after), 30))
            except TelegramForbiddenError:
                await self.users.set_bot_blocked(recipient.telegram_id, True)
                recipient.status = RecipientStatus.BLOCKED
                recipient.error = "bot blocked"
                campaign.blocked_count += 1
                return False
            except TelegramAPIError as exc:
                logger.warning("Broadcast delivery failed (%s): %s", recipient.telegram_id, exc)
                if attempt == 2:
                    recipient.error = str(exc)[:400]
                    return False
                await asyncio.sleep(1 + attempt)
        return False

    async def process_campaign(self, campaign_id: int, *, batch_size: int = 50) -> dict[str, int]:
        campaign = await self.system.campaign(campaign_id)
        if not campaign or campaign.status != CampaignStatus.RUNNING:
            return {"sent": 0, "failed": 0, "blocked": 0}
        rate = max(1.0, get_settings().broadcast_rate_per_second)
        pending = await self.system.pending_recipients(campaign_id, limit=batch_size)
        stats = {"sent": 0, "failed": 0, "blocked": 0}
        for recipient in pending:
            ok = await self._deliver(campaign, recipient)
            if ok:
                recipient.status = RecipientStatus.SENT
                recipient.sent_at = utcnow()
                campaign.success_count += 1
                stats["sent"] += 1
            elif recipient.status != RecipientStatus.BLOCKED:
                recipient.status = RecipientStatus.FAILED
                campaign.failed_count += 1
                stats["failed"] += 1
            else:
                stats["blocked"] += 1
            await asyncio.sleep(1.0 / rate)
        remaining = await self.system.pending_recipients(campaign_id, limit=1)
        if not remaining:
            campaign.status = CampaignStatus.COMPLETED
            campaign.finished_at = utcnow()
            await self.audit.record(actor=self.actor, action="broadcast.completed",
                                    entity_type="broadcast", entity_id=campaign_id,
                                    details={"success": campaign.success_count,
                                             "failed": campaign.failed_count,
                                             "blocked": campaign.blocked_count})
        await self.session.flush()
        return stats

    async def campaign_summary(self, campaign_id: int) -> str:
        c = await self.system.campaign(campaign_id)
        if not c:
            raise NotFoundError("کمپین یافت نشد.")
        return (f"📨 کمپین #{c.id}\nوضعیت: {c.status.value}\nگیرندگان: {c.total_count}\n"
                f"موفق: {c.success_count} | ناموفق: {c.failed_count} | مسدودکننده: {c.blocked_count}")
