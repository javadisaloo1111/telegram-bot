"""Waitlist with FIFO priority, short-lived holds and duplicate-claim prevention."""
from __future__ import annotations

from datetime import date, timedelta

from app.database.base import utcnow
from app.database.models import AppointmentHold, User, Waitlist
from app.database.models.enums import HoldStatus, NotificationKind, WaitlistStatus
from app.repositories import AppointmentRepository, BusinessRepository, SystemRepository
from app.services.access import AccessService
from app.services.audit_service import AuditService
from app.services.exceptions import AccessDeniedError, NotFoundError, PolicyError, ValidationError
from app.services.schedule_service import ScheduleService
from app.utils.persian import format_time, jalali_date, to_local
from app.utils.phone import normalize_mobile
from app.utils.security import secure_token


class WaitlistService:
    def __init__(self, session, actor: User | None = None) -> None:
        self.session = session
        self.actor = actor
        self.biz = BusinessRepository(session)
        self.appts = AppointmentRepository(session)
        self.schedule = ScheduleService(session, actor)
        self.access = AccessService(session, actor)
        self.audit = AuditService(session)

    async def join(self, business_id: int, service_id: int, user: User,
                   customer_name: str, raw_phone: str, desired_date: date) -> Waitlist:
        business = await self.biz.get(business_id)
        if not business:
            raise NotFoundError("کسب‌وکار یافت نشد.")
        settings = await self.biz.settings(business_id)
        if not settings.waitlist_enabled:
            raise PolicyError("لیست انتظار برای این کسب‌وکار غیرفعال است.")
        service = await self.biz.service(business_id, service_id)
        if not service:
            raise NotFoundError("خدمت یافت نشد.")
        phone = normalize_mobile(raw_phone)
        if not phone:
            raise ValidationError("شماره موبایل معتبر نیست.")
        existing = await self.appts.waitlist_entries(
            business_id, service_id, desired_date, statuses=[WaitlistStatus.WAITING, WaitlistStatus.OFFERED]
        )
        if any(e.user_id == user.id for e in existing):
            raise PolicyError("شما قبلاً برای این تاریخ و خدمت در لیست انتظار ثبت شده‌اید.")
        entry = Waitlist(
            business_id=business_id, service_id=service_id, user_id=user.id,
            customer_name=customer_name.strip()[:180], phone=phone, desired_date=desired_date,
        )
        self.session.add(entry)
        await self.session.flush()
        await self.audit.record(actor=user, action="waitlist.join", entity_type="waitlist",
                                entity_id=entry.id, business_id=business_id)
        return entry

    async def my_entries(self, user_id: int) -> list[Waitlist]:
        from sqlalchemy import select
        return list((await self.session.execute(
            select(Waitlist).where(Waitlist.user_id == user_id)
            .order_by(Waitlist.created_at.desc()).limit(30)
        )).scalars())

    async def cancel(self, entry_id: int, actor: User) -> None:
        entry = await self.appts.waitlist_by_id(entry_id)
        if not entry or entry.user_id != actor.id:
            raise AccessDeniedError("به این درخواست دسترسی ندارید.")
        if entry.status not in (WaitlistStatus.WAITING, WaitlistStatus.OFFERED):
            raise PolicyError("این درخواست قابل لغو نیست.")
        if entry.offered_hold_id:
            hold = await self.session.get(AppointmentHold, entry.offered_hold_id)
            if hold and hold.status == HoldStatus.ACTIVE:
                hold.status = HoldStatus.RELEASED
        entry.status = WaitlistStatus.CANCELLED
        await self.session.flush()

    async def promote_for(self, business_id: int, service_id: int | None,
                          day: date, *, limit: int = 3) -> int:
        """Offer freed slots to qualifying waitlist entries in FIFO order."""
        business = await self.biz.get(business_id)
        if not business or business.status.value != "active":
            return 0
        settings = await self.biz.settings(business_id)
        entries = await self.appts.waitlist_entries(
            business_id, service_id, day, statuses=[WaitlistStatus.WAITING]
        )
        promoted = 0
        for entry in entries:
            if promoted >= limit:
                break
            service = await self.biz.service(business_id, entry.service_id) if entry.service_id else None
            if not service or not service.is_active:
                continue
            slots = await self.schedule.generate_slots(business, service, day)
            if not slots:
                continue
            slot = slots[0]
            hold = AppointmentHold(
                business_id=business_id, service_id=service.id, user_id=entry.user_id,
                token=secure_token(16), start_at=slot.start_at, end_at=slot.end_at,
                expires_at=utcnow() + timedelta(minutes=settings.waitlist_offer_minutes),
                status=HoldStatus.ACTIVE,
            )
            self.session.add(hold)
            await self.session.flush()
            entry.status = WaitlistStatus.OFFERED
            entry.offered_hold_id = hold.id
            entry.offered_at = utcnow()
            entry.offer_expires_at = hold.expires_at
            local_start = to_local(slot.start_at, settings.timezone)
            await SystemRepository(
                self.session
            ).enqueue_notification(
                user_id=entry.user_id, business_id=business_id, kind=NotificationKind.WAITLIST_OFFER,
                text=(f"🎉 برای «{business.name}» نوبت آزاد شد!\n"
                      f"🛎 {service.title}\n📅 {jalali_date(day)} ساعت {format_time(local_start)}\n"
                      f"برای رزرو تا {settings.waitlist_offer_minutes} دقیقه آینده اقدام کنید."),
            )
            promoted += 1
        return promoted

    async def expire_offers(self) -> int:
        from sqlalchemy import select
        now = utcnow()
        offers = list((await self.session.execute(
            select(Waitlist).where(
                Waitlist.status == WaitlistStatus.OFFERED,
                Waitlist.offer_expires_at <= now,
            ).limit(200)
        )).scalars())
        expired = 0
        for entry in offers:
            entry.status = WaitlistStatus.EXPIRED
            if entry.offered_hold_id:
                hold = await self.session.get(AppointmentHold, entry.offered_hold_id)
                if hold and hold.status == HoldStatus.ACTIVE:
                    hold.status = HoldStatus.EXPIRED
            expired += 1
            await self.promote_for(entry.business_id, entry.service_id, entry.desired_date)
        if expired:
            await self.session.flush()
        return expired
