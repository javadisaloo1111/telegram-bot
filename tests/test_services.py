"""Integration tests for tenant isolation, booking concurrency, waitlist, reports, broadcasts."""
from __future__ import annotations

from datetime import datetime, timedelta
from datetime import time as dtime

import pytest

from app.database.models import (
    AppointmentStatus,
    BroadcastAudience,
    CampaignStatus,
    ChangeSource,
    HoldStatus,
    NotificationKind,
    TicketCategory,
    WaitlistStatus,
)
from app.services import (
    BookingService,
    BroadcastService,
    BusinessService,
    NotificationService,
    ReportService,
    ReviewService,
    ScheduleService,
    SupportService,
    WaitlistService,
)
from app.services.audit_service import AuditService
from app.services.exceptions import BookingConflictError, ValidationError
from app.utils.persian import from_local


def _slot(seeded, hour=9):
    local = datetime.combine(seeded["day"], dtime(hour, 0))
    return from_local(local, "Asia/Tehran")


class BotStub:
    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, **kwargs):
        self.sent.append((chat_id, text, kwargs))
        return type("Msg", (), {"message_id": len(self.sent)})()


@pytest.mark.asyncio
async def test_registration_categories_links_and_soft_delete(session, seeded):
    owner, biz, admin = seeded["owner"], seeded["business"], seeded["admin"]
    bs = BusinessService(session, owner)
    cats = await bs.categories()
    assert len(cats) >= 10
    from app.repositories import BusinessRepository
    link = await bs.ensure_public_link(biz)
    assert link and len(link.token) >= 12
    assert bs.deep_link(link.token).startswith("https://t.me/")
    old_token = link.token
    new_link = await bs.regenerate_link(biz.id, deactivate_old=False)
    assert new_link.token != old_token
    all_links = await BusinessRepository(session).links(biz.id)
    assert any(link_old.token == old_token for link_old in all_links)  # old QR stays valid
    stats = await BusinessRepository(session).link_stats(biz.id, new_link.id)
    assert "visits" in stats and "unique" in stats
    soft = await BusinessService(session, admin).soft_delete(biz.id)
    assert soft.deleted_at is not None


@pytest.mark.asyncio
async def test_booking_concurrency_and_tenant_isolation(session, seeded):
    booking = BookingService(session)
    svc, biz, cust1, cust2 = seeded["service"], seeded["business"], seeded["cust1"], seeded["cust2"]
    start = _slot(seeded)

    a1 = await booking.create_booking(
        biz.id, service_id=svc.id, start_at=start, customer_name="علی",
        phone="09123456789", actor=cust1,
    )
    assert a1.public_code and len(a1.public_code) >= 8
    assert a1.status == AppointmentStatus.CONFIRMED
    with pytest.raises(BookingConflictError):
        await booking.create_booking(
            biz.id, service_id=svc.id, start_at=start, customer_name="سارا",
            phone="09129999999", actor=cust2,
        )

    from app.repositories import AppointmentRepository
    repo = AppointmentRepository(session)
    assert [a.id for a in await repo.by_user(cust1.id)] == [a1.id]
    assert await repo.by_user(cust2.id) == []
    assert [a.id for a in await repo.by_business(biz.id)] == [a1.id]

    await booking.cancel_by_customer(a1.id, cust1)
    assert a1.status == AppointmentStatus.CANCELLED_CUSTOMER
    a2 = await booking.create_booking(
        biz.id, service_id=svc.id, start_at=start, customer_name="سارا",
        phone="09129999999", actor=cust2,
    )
    assert a2.status == AppointmentStatus.CONFIRMED


@pytest.mark.asyncio
async def test_holds_expire_and_waitlist_claim(session, seeded):
    booking = BookingService(session)
    waitlist = WaitlistService(session)
    biz, svc, cust1, cust2 = seeded["business"], seeded["service"], seeded["cust1"], seeded["cust2"]
    start = _slot(seeded)

    hold = await booking.create_hold(biz.id, svc.id, cust1, start)
    assert hold.status == HoldStatus.ACTIVE
    with pytest.raises(BookingConflictError):
        await booking.create_booking(
            biz.id, service_id=svc.id, start_at=start, customer_name="سارا",
            phone="09129999999", actor=cust2,
        )

    hold.expires_at = hold.expires_at - timedelta(hours=1)
    await session.flush()
    expired = await booking.expire_holds()
    assert expired >= 1
    a = await booking.create_booking(
        biz.id, service_id=svc.id, start_at=start, customer_name="سارا",
        phone="09129999999", actor=cust2,
    )
    assert a.status == AppointmentStatus.CONFIRMED

    # A fresh waitlist entry on a free slot is promoted with a hold, then claimed
    entry = await waitlist.join(biz.id, svc.id, cust1, "علی", "09123456789", seeded["day"])
    assert entry.status == WaitlistStatus.WAITING
    promoted = await waitlist.promote_for(biz.id, svc.id, seeded["day"])
    assert promoted >= 1
    assert entry.status == WaitlistStatus.OFFERED
    claimed = await booking.claim_waitlist_offer(entry.id, cust1)
    assert claimed.status == AppointmentStatus.CONFIRMED
    assert entry.status == WaitlistStatus.BOOKED

@pytest.mark.asyncio
async def test_reports_notifications_reviews_support_audit(session, seeded):
    biz, svc, cust1, owner, admin = (
        seeded["business"], seeded["service"], seeded["cust1"], seeded["owner"], seeded["admin"],
    )
    booking = BookingService(session)
    start = _slot(seeded)
    a = await booking.create_booking(
        biz.id, service_id=svc.id, start_at=start, customer_name="علی",
        phone="09123456789", actor=cust1,
    )
    await booking.change_status(a.id, AppointmentStatus.COMPLETED, actor=owner, source=ChangeSource.BUSINESS)
    await ReviewService(session).create(a.id, cust1, 5, "عالی بود")

    rep = ReportService(session, owner)
    stats = await rep.business_report(biz.id, period="year")
    assert stats["period"] >= 1
    csv_bytes, _ = await rep.export_business_bookings(biz.id, fmt="csv")
    xlsx_bytes, _ = await rep.export_business_bookings(biz.id, fmt="excel")
    assert csv_bytes.startswith(b"\xef\xbb\xbf") and xlsx_bytes.startswith(b"PK")
    with pytest.raises(ValidationError):
        await rep.export_business_bookings(biz.id, fmt="exe")

    bot = BotStub()
    ns = NotificationService(session, bot)
    from app.repositories import SystemRepository
    await SystemRepository(session).enqueue_notification(
        user_id=cust1.id, kind=NotificationKind.BOOKING_CONFIRMED, text="تست اعلان"
    )
    result = await ns.flush_notifications(10)
    assert result["sent"] >= 1 and bot.sent

    support = SupportService(session, cust1)
    ticket = await support.create_ticket(cust1, TicketCategory.OTHER, "سوال درباره رزرو")
    await SupportService(session, admin).reply(ticket.id, admin, "پاسخ دادیم")
    from sqlalchemy import select

    from app.database.models import SupportMessage
    msgs = (await session.execute(select(SupportMessage).where(SupportMessage.ticket_id == ticket.id))).scalars()
    assert len(list(msgs)) == 2

    await AuditService(session).record(
        actor=admin, action="test.action", entity_type="system", details={"info": "testing"}
    )
    entries = await SystemRepository(session).audit_logs(limit=10)
    assert any(e.action == "test.action" for e in entries)


@pytest.mark.asyncio
async def test_broadcast_campaign(session, seeded):
    admin = seeded["admin"]
    bs = BroadcastService(session, admin, BotStub())
    campaign, count = await bs.create_campaign(
        audience=BroadcastAudience.ALL, text="اطلاع‌رسانی عمومی"
    )
    assert campaign.status == CampaignStatus.RUNNING and count >= 4
    result = await bs.process_campaign(campaign.id, batch_size=50)
    assert result["sent"] >= 4


@pytest.mark.asyncio
async def test_schedule_overrides_and_breaks(session, seeded):
    biz, owner, svc = seeded["business"], seeded["owner"], seeded["service"]
    day = seeded["day"]
    overrides = await ScheduleService(session, owner).set_override(
        biz.id, day, is_open=True,
        intervals=[{"start": "08:00", "end": "09:00", "capacity": 1},
                   {"start": "09:30", "end": "11:00", "capacity": 1}],
    )
    assert overrides.intervals
    slots = await ScheduleService(session, owner).generate_slots(biz, svc, day)
    # 08:00-09:00 and 09:30-11:00 in 30-minute steps; 09:00 is excluded by break
    starts = [s.start_at for s in slots]
    assert _slot(seeded, 9) not in starts
    assert _slot(seeded, 8) in starts
    with pytest.raises(ValidationError):
        await ScheduleService(session, owner).set_override(
            biz.id, day, is_open=True,
            intervals=[{"start": "09:00", "end": "17:00"}, {"start": "16:00", "end": "18:00"}],
        )
