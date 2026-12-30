"""Background jobs: reminder deduplication, holds/offers expiry, digests, broadcasts."""
from __future__ import annotations

from datetime import time as dtime
from datetime import timedelta

import pytest

from app.background import build_scheduler, jobs
from app.database.base import utcnow
from app.database.models import (
    AppointmentReminder,
)
from app.database.models.enums import (
    AppointmentStatus,
    ReminderRecipient,
    ReminderStatus,
)
from app.services import BookingService, BroadcastService
from app.utils.persian import from_local


@pytest.mark.asyncio
async def test_reminders_claim_atomic_and_no_duplicates(db, session, seeded, fake_bot):
    booking = BookingService(session)
    biz, svc, cust1 = seeded["business"], seeded["service"], seeded["cust1"]
    start = from_local(
        __import__("datetime").datetime.combine(seeded["day"], dtime(9, 0)), "Asia/Tehran"
    )
    appt = await booking.create_booking(
        biz.id, service_id=svc.id, start_at=start, customer_name="علی",
        phone="09123456789", actor=cust1,
    )
    await session.commit()
    reminder = (
        await session.execute(
            __import__("sqlalchemy").select(AppointmentReminder).where(
                AppointmentReminder.appointment_id == appt.id,
                AppointmentReminder.recipient == ReminderRecipient.CUSTOMER,
            )
        )
    ).scalars().first()
    assert reminder is not None
    reminder.scheduled_at = utcnow() - timedelta(minutes=1)
    reminder.status = ReminderStatus.PENDING
    await session.commit()

    first = await jobs.run_reminders_once(db, fake_bot)
    second = await jobs.run_reminders_once(db, fake_bot)
    assert first["sent"] == 1
    assert second["sent"] == 0 and second["skipped"] == 0
    assert len(fake_bot.messages) == 1


@pytest.mark.asyncio
async def test_holds_offers_and_stale_appointments(db, session, seeded, fake_bot):
    booking = BookingService(session)
    biz, svc, cust1 = seeded["business"], seeded["service"], seeded["cust1"]
    start = from_local(
        __import__("datetime").datetime.combine(seeded["day"], dtime(9, 0)), "Asia/Tehran"
    )
    hold = await booking.create_hold(biz.id, svc.id, cust1, start)
    hold.expires_at = utcnow() - timedelta(minutes=1)
    await session.commit()

    stats = await jobs.run_holds_and_waitlist_once(db, fake_bot)
    assert stats["expired_holds"] >= 1

    # Stale pending booking is expired automatically
    appt = await booking.create_booking(
        biz.id, service_id=svc.id, start_at=start, customer_name="علی",
        phone="09123456789", actor=cust1, auto_confirm_override=False,
    )
    if appt.status == AppointmentStatus.PENDING:
        appt.start_at = utcnow() - timedelta(hours=3)
        await session.commit()
        assert await jobs.run_expire_appointments_once(db) >= 1


@pytest.mark.asyncio
async def test_broadcasts_and_daily_digests(db, session, seeded, fake_bot):
    from app.database.models.enums import BroadcastAudience
    from app.repositories import BusinessRepository
    admin = seeded["admin"]
    campaign, count = await BroadcastService(session, admin, fake_bot).create_campaign(
        audience=BroadcastAudience.ALL, text="پیام تستی"
    )
    await session.commit()
    stats = await jobs.run_broadcasts_once(db, fake_bot)
    assert stats["sent"] >= count

    settings = await BusinessRepository(session).settings(seeded["business"].id)
    local_now = __import__("app.utils.persian", fromlist=["to_local"]).to_local(
        utcnow(), settings.timezone
    )
    settings.daily_digest_enabled = True
    settings.daily_digest_time = local_now.strftime("%H:%M")
    await session.commit()
    sent = await jobs.run_daily_digests_once(db, fake_bot)
    assert sent >= 1


def test_scheduler_jobs_registered(db, fake_bot):
    scheduler = build_scheduler(db, fake_bot)
    ids = {j.id for j in scheduler.get_jobs()}
    assert {"reminders", "holds", "notifications", "broadcasts", "digests",
            "expire_appointments"} <= ids
