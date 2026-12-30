"""System settings, audit, logs, notifications and broadcast campaigns."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select

from app.database.base import utcnow
from app.database.models import (
    AuditLog,
    BotSetting,
    BroadcastCampaign,
    BroadcastRecipient,
    Notification,
    SystemLog,
)
from app.database.models.enums import CampaignStatus, DeliveryStatus, RecipientStatus


class SystemRepository:
    def __init__(self, session):
        self.session = session

    async def settings(self) -> BotSetting:
        setting = await self.session.get(BotSetting, 1)
        if setting is None:
            setting = BotSetting(id=1)
            self.session.add(setting)
            await self.session.flush()
        return setting

    async def audit(self, *, actor_user_id: int | None, actor_telegram_id: int | None,
                    action: str, entity_type: str, entity_id: str | None = None,
                    business_id: int | None = None, details: dict | None = None) -> AuditLog:
        entry = AuditLog(
            actor_user_id=actor_user_id, actor_telegram_id=actor_telegram_id,
            action=action, entity_type=entity_type, entity_id=str(entity_id) if entity_id else None,
            business_id=business_id, details_json=details,
        )
        self.session.add(entry)
        await self.session.flush()
        return entry

    async def audit_logs(self, *, limit: int = 30, action: str | None = None) -> list[AuditLog]:
        stmt = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)
        if action:
            stmt = stmt.where(AuditLog.action == action)
        return list((await self.session.execute(stmt)).scalars())

    async def log_error(self, *, level: str, module: str, message: str,
                        request_id: str | None = None, status: str = "logged",
                        exception_type: str | None = None) -> SystemLog:
        entry = SystemLog(
            level=level, module=module, message=message[:4000], request_id=request_id,
            status=status, exception_type=exception_type,
        )
        self.session.add(entry)
        await self.session.flush()
        return entry

    async def system_logs(self, *, level: str | None = None, limit: int = 30) -> list[SystemLog]:
        stmt = select(SystemLog).order_by(SystemLog.created_at.desc()).limit(limit)
        if level:
            stmt = stmt.where(SystemLog.level == level)
        return list((await self.session.execute(stmt)).scalars())

    async def enqueue_notification(self, *, user_id: int, text: str, kind,
                                   business_id: int | None = None,
                                   appointment_id: int | None = None,
                                   scheduled_at: datetime | None = None) -> Notification:
        note = Notification(
            user_id=user_id, text=text, kind=kind, business_id=business_id,
            appointment_id=appointment_id, scheduled_at=scheduled_at or utcnow(),
        )
        self.session.add(note)
        await self.session.flush()
        return note

    async def pending_notifications(self, limit: int = 100) -> list[Notification]:
        return list((await self.session.execute(
            select(Notification).where(
                Notification.status == DeliveryStatus.PENDING,
                Notification.scheduled_at <= utcnow(),
            ).order_by(Notification.created_at).limit(limit)
        )).scalars())

    async def notification_count(self, *, user_id: int, kind, appointment_id: int | None = None) -> int:
        stmt = select(func.count(Notification.id)).where(
            Notification.user_id == user_id, Notification.kind == kind,
        )
        if appointment_id is not None:
            stmt = stmt.where(Notification.appointment_id == appointment_id)
        return int(await self.session.scalar(stmt)) or 0

    async def campaign(self, campaign_id: int) -> BroadcastCampaign | None:
        return await self.session.get(BroadcastCampaign, campaign_id)

    async def running_campaigns(self) -> list[BroadcastCampaign]:
        return list((await self.session.execute(
            select(BroadcastCampaign).where(BroadcastCampaign.status == CampaignStatus.RUNNING)
        )).scalars())

    async def pending_recipients(self, campaign_id: int, limit: int = 100) -> list[BroadcastRecipient]:
        return list((await self.session.execute(
            select(BroadcastRecipient).where(
                BroadcastRecipient.campaign_id == campaign_id,
                BroadcastRecipient.status == RecipientStatus.PENDING,
            ).order_by(BroadcastRecipient.id).limit(limit)
        )).scalars())
