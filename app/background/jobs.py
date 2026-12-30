"""Background jobs: reminders, holds, waitlist offers, digests, broadcasts, notifications."""
from __future__ import annotations

import logging
from datetime import timedelta

from aiogram import Bot
from sqlalchemy import select, update

from app.database import Database
from app.database.base import utcnow
from app.database.models import Appointment, AppointmentReminder, BusinessOwner, Notification
from app.database.models.enums import (
    BLOCKING_APPOINTMENT_STATUSES,
    AppointmentStatus,
    NotificationKind,
    ReminderStatus,
)
from app.repositories import BusinessRepository, SystemRepository, UserRepository
from app.services import BookingService, BroadcastService, NotificationService, WaitlistService
from app.utils.persian import format_time, jalali_date, to_local

logger = logging.getLogger(__name__)


async def run_reminders_once(db: Database, bot: Bot | None = None, *, limit: int = 100) -> dict[str, int]:
    """Claim pending reminders atomically and deliver them (no duplicates)."""
    stats = {"sent": 0, "failed": 0, "skipped": 0}
    async with db.session() as session:
        notification_service = NotificationService(session, bot)
        items = await session.scalars(
            select(AppointmentReminder)
            .where(
                AppointmentReminder.status == ReminderStatus.PENDING,
                AppointmentReminder.scheduled_at <= utcnow(),
            )
            .order_by(AppointmentReminder.scheduled_at)
            .limit(limit)
        )
        for reminder in list(items):
            appt = await session.get(Appointment, reminder.appointment_id)
            if not appt or appt.status not in BLOCKING_APPOINTMENT_STATUSES:
                await session.execute(
                    update(AppointmentReminder).where(
                        AppointmentReminder.id == reminder.id,
                        AppointmentReminder.status == ReminderStatus.PENDING,
                    ).values(status=ReminderStatus.SKIPPED)
                )
                stats["skipped"] += 1
                continue
            # Atomic claim prevents duplicate sends across multiple workers
            res = await session.execute(
                update(AppointmentReminder).where(
                    AppointmentReminder.id == reminder.id,
                    AppointmentReminder.status == ReminderStatus.PENDING,
                ).values(status=ReminderStatus.SENT, sent_at=utcnow())
            )
            if not res.rowcount:
                continue
            biz = await BusinessRepository(session).get(appt.business_id)
            settings = await BusinessRepository(session).settings(appt.business_id)
            tz = settings.timezone
            local = to_local(appt.start_at, tz)
            if reminder.recipient_user_id is None:
                stats["skipped"] += 1
                continue
            user = await UserRepository(session).by_id(reminder.recipient_user_id)
            if not user or user.is_bot_blocked or not user.is_active or not user.notification_enabled:
                stats["skipped"] += 1
                continue
            label = f" ({reminder.offset_minutes} دقیقه قبل)" if reminder.offset_minutes else ""
            text = (f"⏰ یادآوری{label}\n🏢 {biz.name if biz else '—'} | 🛎 {appt.service_title_snapshot}\n"
                    f"📅 {jalali_date(local.date()) if local else '—'} ساعت {format_time(local)}\n"
                    f"🔖 کد: {appt.public_code}")
            ok = await notification_service.send_text(user.telegram_id, text)
            if not ok:
                await session.execute(
                    update(AppointmentReminder).where(AppointmentReminder.id == reminder.id)
                    .values(status=ReminderStatus.FAILED, error="delivery failed")
                )
                stats["failed"] += 1
            else:
                stats["sent"] += 1
        await session.commit()
    if stats["failed"] or stats["sent"]:
        logger.info("Reminder job: %s", stats)
    return stats


async def run_holds_and_waitlist_once(db: Database, bot: Bot | None = None) -> dict[str, int]:
    async with db.session() as session:
        booking = BookingService(session, None)
        expired_holds = await booking.expire_holds()
        expired_offers = await WaitlistService(session, None).expire_offers()
        delivered = await NotificationService(session, bot).flush_notifications(limit=50)
        await session.commit()
    return {"expired_holds": expired_holds, "expired_offers": expired_offers, **delivered}


async def run_notifications_once(db: Database, bot: Bot | None = None) -> dict[str, int]:
    async with db.session() as session:
        stats = await NotificationService(session, bot).flush_notifications(limit=100)
        await session.commit()
    return stats


async def run_broadcasts_once(service_or_db: BroadcastService | Database,
                              bot: Bot | None = None, *, batch_size: int = 40) -> dict[str, int]:
    totals = {"sent": 0, "failed": 0, "blocked": 0}
    if isinstance(service_or_db, Database):
        db = service_or_db
        async with db.session() as session:
            campaigns = await SystemRepository(session).running_campaigns()
            campaign_ids = [c.id for c in campaigns]
        for cid in campaign_ids:
            async with db.session() as session:
                svc = BroadcastService(session, bot=bot)
                stats = await svc.process_campaign(cid, batch_size=batch_size)
                await session.commit()
                for k in totals:
                    totals[k] += stats.get(k, 0)
        return totals
    campaigns = await SystemRepository(service_or_db.session).running_campaigns()
    if not campaigns:
        return totals
    return await service_or_db.process_campaign(campaigns[0].id, batch_size=batch_size)


async def run_daily_digests_once(db: Database, bot: Bot | None = None) -> int:
    now = utcnow()
    sent = 0
    async with db.session() as session:
        biz_repo = BusinessRepository(session)
        sys_repo = SystemRepository(session)
        businesses = await biz_repo.list(limit=10000)
        for biz in businesses:
            settings = await biz_repo.settings(biz.id)
            local_now = to_local(now, settings.timezone)
            digest_time = local_now.strftime("%H:%M") if local_now else now.strftime("%H:%M")
            if not settings.daily_digest_enabled or settings.daily_digest_time != digest_time:
                continue
            owners = list((await session.execute(
                select(BusinessOwner.user_id).where(BusinessOwner.business_id == biz.id)
            )).scalars())
            for uid in set(owners):
                existing = await sys_repo.session.scalar(
                    select(Notification.id).where(
                        Notification.user_id == uid,
                        Notification.business_id == biz.id,
                        Notification.kind == NotificationKind.DAILY_DIGEST,
                        Notification.created_at >= now.replace(hour=0, minute=0, second=0, microsecond=0),
                    )
                )
                if existing:
                    continue
                start = now.replace(hour=0, minute=0, second=0, microsecond=0)
                today_count = await _appointment_count(session, biz.id, start, start + timedelta(days=1))
                await sys_repo.enqueue_notification(
                    user_id=uid, business_id=biz.id, kind=NotificationKind.DAILY_DIGEST,
                    text=f"📅 رزروهای امروز «{biz.name}»: {today_count} نوبت",
                )
                sent += 1
        await NotificationService(session, bot).flush_notifications(limit=100)
        await session.commit()
    return sent


async def _appointment_count(session, business_id: int, start, end) -> int:
    from sqlalchemy import func
    return int(await session.scalar(
        select(func.count(Appointment.id)).where(
            Appointment.business_id == business_id,
            Appointment.start_at >= start, Appointment.start_at < end,
            Appointment.status.in_(BLOCKING_APPOINTMENT_STATUSES),
        )
    )) or 0


async def run_expire_appointments_once(db: Database) -> int:
    """Expire stale pending bookings after their start time + 60 minutes."""
    cutoff = utcnow() - timedelta(minutes=60)
    async with db.session() as session:
        stale = list((await session.execute(
            select(Appointment).where(
                Appointment.status == AppointmentStatus.PENDING,
                Appointment.start_at <= cutoff,
            ).limit(200)
        )).scalars())
        for appt in stale:
            appt.status = AppointmentStatus.EXPIRED
            from app.database.models import AppointmentStatusHistory
            from app.database.models.enums import ChangeSource
            session.add(AppointmentStatusHistory(
                appointment_id=appt.id, old_status=AppointmentStatus.PENDING,
                new_status=AppointmentStatus.EXPIRED, source=ChangeSource.SYSTEM,
                reason="انقضای خودکار",
            ))
        await session.commit()
        return len(stale)
