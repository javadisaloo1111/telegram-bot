"""Transactional appointment booking with real PostgreSQL locking and conflict control."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, time, timedelta
from typing import Any

from sqlalchemy import delete, select, text

from app.database.base import utcnow
from app.database.models import (
    Appointment,
    AppointmentHold,
    AppointmentReminder,
    AppointmentStatusHistory,
    CustomerProfile,
    User,
)
from app.database.models.enums import (
    BLOCKING_APPOINTMENT_STATUSES,
    AppointmentStatus,
    BookingSource,
    ChangeSource,
    HoldStatus,
    NotificationKind,
    ReminderRecipient,
    ReminderStatus,
    WaitlistStatus,
)
from app.repositories import (
    AppointmentRepository,
    BusinessRepository,
    SystemRepository,
    UserRepository,
)
from app.services.access import AccessService
from app.services.audit_service import AuditService
from app.services.exceptions import (
    AccessDeniedError,
    BookingConflictError,
    NotFoundError,
    PolicyError,
    ValidationError,
)
from app.services.schedule_service import ScheduleService
from app.services.waitlist_service import WaitlistService
from app.utils.persian import format_price, format_time, from_local, jalali_date, to_local
from app.utils.phone import normalize_mobile
from app.utils.security import secure_token


# In-process serialization for SQLite (development/tests); PostgreSQL uses
# pg_advisory_xact_lock which serializes across processes and replicas.
class _ReentrantLock:
    """asyncio.Lock that allows re-entry from the same task (needed for reschedule)."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._owner: int | None = None
        self._depth = 0

    async def acquire(self) -> None:
        task_id = id(asyncio.current_task())
        if self._owner == task_id:
            self._depth += 1
            return
        await self._lock.acquire()
        self._owner = task_id
        self._depth = 1

    def release(self) -> None:
        if self._owner != id(asyncio.current_task()) or self._depth == 0:
            raise RuntimeError("Lock released by non-owner")
        self._depth -= 1
        if self._depth == 0:
            self._owner = None
            self._lock.release()

    async def __aenter__(self):
        await self.acquire()
        return self

    async def __aexit__(self, *_args):
        self.release()


_SQLITE_LOCKS: dict[Any, _ReentrantLock] = {}


def _sqlite_lock(key: Any) -> _ReentrantLock:
    if key not in _SQLITE_LOCKS:
        _SQLITE_LOCKS[key] = _ReentrantLock()
    return _SQLITE_LOCKS[key]


class BookingService:
    def __init__(self, session, actor: User | None = None) -> None:
        self.session = session
        self.actor = actor
        self.appts = AppointmentRepository(session)
        self.biz = BusinessRepository(session)
        self.users = UserRepository(session)
        self.system = SystemRepository(session)
        self.schedule = ScheduleService(session, actor)
        self.access = AccessService(session, actor)
        self.audit = AuditService(session)
        self.waitlist = WaitlistService(session, actor)

    @asynccontextmanager
    async def _critical(self, business_id: int, *start_times: datetime):
        """Acquire deterministic, transaction-scoped locks on PostgreSQL / SQLite."""
        tz = (await self.biz.settings(business_id)).timezone
        days = sorted({to_local(dt, tz).date().isoformat() for dt in start_times})
        if self.appts.is_postgres:
            for day in days:
                await self.appts.advisory_lock("booking", business_id, day)
            await self.session.execute(
                text("SELECT id FROM businesses WHERE id = :bid FOR UPDATE"), {"bid": business_id}
            )
            yield
        else:
            async with _sqlite_lock((business_id, tuple(days))):
                yield

    async def get(self, appointment_id: int) -> Appointment:
        appt = await self.appts.get(appointment_id)
        if not appt:
            raise NotFoundError("رزرو یافت نشد.")
        return appt

    async def _upsert_customer(self, business_id: int, user_id: int | None,
                               full_name: str, phone: str) -> CustomerProfile:
        profile = await self.appts.profile_by_phone(business_id, phone)
        if profile:
            if user_id and not profile.user_id:
                profile.user_id = user_id
            if full_name and profile.full_name != full_name:
                profile.full_name = full_name
            await self.session.flush()
            return profile
        profile = CustomerProfile(
            business_id=business_id, user_id=user_id, full_name=full_name, phone=phone
        )
        self.session.add(profile)
        await self.session.flush()
        return profile

    async def _schedule_reminders(self, appt: Appointment, business_id: int) -> None:
        settings = await self.biz.settings(business_id)
        # Remove pending reminders from a previous time before recreating
        await self.session.execute(
            delete(AppointmentReminder).where(
                AppointmentReminder.appointment_id == appt.id,
                AppointmentReminder.status == ReminderStatus.PENDING,
            )
        )
        now = utcnow()
        for offset in list(dict.fromkeys(settings.reminder_offsets_minutes)):
            scheduled = appt.start_at - timedelta(minutes=int(offset))
            if scheduled <= now or appt.status not in BLOCKING_APPOINTMENT_STATUSES:
                continue
            if appt.user_id:
                self.session.add(AppointmentReminder(
                    appointment_id=appt.id, recipient=ReminderRecipient.CUSTOMER,
                    recipient_user_id=appt.user_id, offset_minutes=int(offset),
                    scheduled_at=scheduled, status=ReminderStatus.PENDING,
                ))
            if offset >= 1440:
                owner = await self.biz.get(business_id)
                if owner:
                    from app.database.models import BusinessOwner
                    owner_links = list((await self.session.execute(
                        select(BusinessOwner.user_id).where(BusinessOwner.business_id == business_id)
                    )).scalars())
                    for uid in owner_links:
                        self.session.add(AppointmentReminder(
                            appointment_id=appt.id, recipient=ReminderRecipient.OWNER,
                            recipient_user_id=uid, offset_minutes=int(offset),
                            scheduled_at=scheduled, status=ReminderStatus.PENDING,
                        ))
        await self.session.flush()

    async def _notify_parties(self, appt: Appointment, business, event: str) -> None:
        settings = await self.biz.settings(business.id)
        local = to_local(appt.start_at, settings.timezone)
        date_text = jalali_date(local.date()) if local else "—"
        time_text = format_time(local)
        mapping = {
            "created": (NotificationKind.BOOKING_CREATED,
                        f"📥 رزرو جدید: {appt.customer_name} — {appt.service_title_snapshot} — "
                        f"{date_text} {time_text} (کد: {appt.public_code})", True),
            "confirmed": (NotificationKind.BOOKING_CONFIRMED,
                          f"✅ رزرو شما تأیید شد: {business.name} — {appt.service_title_snapshot} — "
                          f"{date_text} {time_text}", False),
            "pending": (NotificationKind.BOOKING_CREATED,
                        f"📥 درخواست رزرو شما ثبت شد: {business.name} — {appt.service_title_snapshot} — "
                        f"{date_text} {time_text} (کد: {appt.public_code})\n وضعیت: در انتظار تأیید", False),
            "rejected": (NotificationKind.BOOKING_REJECTED,
                         f"❌ رزرو شما رد شد: {business.name} — {appt.service_title_snapshot} — "
                         f"{date_text} {time_text}", False),
            "cancelled": (NotificationKind.BOOKING_CANCELLED,
                          f"❌ رزرو شما لغو شد: {business.name} — {appt.service_title_snapshot} — "
                          f"{date_text} {time_text}", False),
            "rescheduled": (NotificationKind.BOOKING_RESCHEDULED,
                            f"🕒 زمان رزرو شما تغییر یافت: {business.name} — "
                            f"{appt.service_title_snapshot} — {date_text} {time_text}", False),
        }
        if event not in mapping:
            return
        kind, customer_text, notify_owner = mapping[event]
        if appt.user_id and (appt.user_id != (self.actor.id if self.actor else None) or event != "created"):
            await self.system.enqueue_notification(
                user_id=appt.user_id, text=customer_text, kind=kind,
                business_id=business.id, appointment_id=appt.id,
            )
        if notify_owner:
            from app.database.models import BusinessOwner
            owner_ids = list((await self.session.execute(
                select(BusinessOwner.user_id).where(BusinessOwner.business_id == business.id)
            )).scalars())
            for uid in set(owner_ids):
                # Avoid duplicate ping when owner made a manual booking
                if uid != (self.actor.id if self.actor else None):
                    await self.system.enqueue_notification(
                        user_id=uid, text=customer_text, kind=NotificationKind.BOOKING_CREATED,
                        business_id=business.id, appointment_id=appt.id,
                    )

    def _add_history(self, appt: Appointment, old_status: AppointmentStatus | None,
                     source: ChangeSource, reason: str | None = None) -> None:
        self.session.add(AppointmentStatusHistory(
            appointment_id=appt.id, old_status=old_status, new_status=appt.status,
            changed_by_user_id=self.actor.id if self.actor else None,
            source=source, reason=reason,
        ))

    async def create_booking(
        self, business_id: int, *, service_id: int, start_at: datetime,
        customer_name: str, phone: str, actor: User | None = None,
        note: str | None = None, source: BookingSource = BookingSource.BOT,
        hold_token: str | None = None, manual: bool = False,
        auto_confirm_override: bool | None = None,
    ) -> Appointment:
        actor = actor or self.actor
        if manual:
            await self.access.require_business_owner(business_id, actor)
        if actor is None:
            raise ValidationError("شناسه کاربر الزامی است.")
        business = await self.biz.get(business_id)
        if not business:
            raise NotFoundError("کسب‌وکار یافت نشد.")
        settings = await self.biz.settings(business_id)
        global_settings = await self.system.settings()
        if business.status.value != "active":
            raise PolicyError("این کسب‌وکار در حال حاضر پذیرای رزرو نیست.")
        if not manual and not settings.allow_online_booking:
            raise PolicyError("رزرو آنلاین برای این کسب‌وکار غیرفعال است.")
        service = await self.biz.service(business_id, service_id)
        if not service:
            raise NotFoundError("خدمت یافت نشد.")
        if not manual and (not service.is_active or not service.online_booking):
            raise PolicyError("این خدمت قابل رزرو آنلاین نیست.")
        clean_phone = normalize_mobile(phone)
        if not clean_phone:
            raise ValidationError("شماره موبایل معتبر نیست. مثال: 09123456789")
        clean_name = (customer_name or "").strip()
        if not clean_name or len(clean_name) > 180:
            raise ValidationError("نام و نام خانوادگی را وارد کنید.")
        if start_at.tzinfo is None:
            raise ValidationError("زمان رزرو باید با منطقه زمانی مشخص باشد.")

        async with self._critical(business_id, start_at):
            local_day = to_local(start_at, settings.timezone).date()
            slots = await self.schedule.generate_slots(
                business, service, local_day, exclude_hold_token=hold_token
            )
            matching = next((s for s in slots if s.start_at == start_at), None)
            if matching is None:
                alternatives = [s.start_at.isoformat() for s in slots[:4]]
                raise BookingConflictError(
                    "بازه انتخاب‌شده پر شده است یا خارج از ساعات کاری است.", alternatives=alternatives
                )
            active_limit = min(settings.max_active_bookings_per_customer,
                               global_settings.max_active_bookings_per_customer)
            count = await self.appts.active_bookings_count(actor.id, clean_phone, business_id)
            if count >= active_limit:
                raise PolicyError(
                    f"حداکثر {active_limit} رزرو فعال برای هر مشتری مجاز است."
                )
            hold = None
            if hold_token:
                hold = await self.appts.hold_by_token(hold_token)
                if (not hold or hold.status != HoldStatus.ACTIVE
                        or hold.expires_at <= utcnow() or hold.business_id != business_id
                        or hold.start_at != matching.start_at or hold.user_id != actor.id):
                    raise BookingConflictError("نگهداری زمان منقضی شده است. لطفاً دوباره انتخاب کنید.")
                hold.status = HoldStatus.CONVERTED

            profile = await self._upsert_customer(business_id, actor.id, clean_name, clean_phone)
            day_start = from_local(datetime.combine(local_day, time(0, 0)), settings.timezone)
            queue_number = await self.appts.daily_queue_number(business_id, day_start, day_start + timedelta(days=1))
            should_auto_confirm = (
                auto_confirm_override if auto_confirm_override is not None
                else (manual or (settings.auto_approve_bookings and not global_settings.require_booking_approval))
            )
            status = AppointmentStatus.CONFIRMED if should_auto_confirm else AppointmentStatus.PENDING
            appt = Appointment(
                business_id=business_id, service_id=service.id,
                customer_profile_id=profile.id, user_id=actor.id,
                public_code="N" + secure_token(9).upper(), queue_number=queue_number,
                service_title_snapshot=service.title, customer_name=clean_name, phone=clean_phone,
                start_at=matching.start_at, end_at=matching.end_at,
                duration_minutes=service.duration_minutes,
                price_snapshot=service.price, price_display_snapshot=service.price_display_mode,
                status=status,
                source=BookingSource.MANUAL if manual else (source or BookingSource.BOT),
                created_by_user_id=actor.id,
                confirmed_by_user_id=actor.id if status == AppointmentStatus.CONFIRMED else None,
                customer_note=note[:2000] if note else None,
            )
            self.session.add(appt)
            await self.session.flush()
            if hold:
                hold.appointment_id = appt.id
            self._add_history(appt, None, ChangeSource.CUSTOMER if manual else ChangeSource.CUSTOMER)
            await self._schedule_reminders(appt, business_id)
            await self._notify_parties(appt, business, "confirmed" if status == AppointmentStatus.CONFIRMED else "pending")
            if not manual:
                await self._notify_parties(appt, business, "created")
            await self.audit.record(actor=actor, action="appointment.create", entity_type="appointment",
                                    entity_id=appt.id, business_id=business_id,
                                    details={"code": appt.public_code, "status": status.value})
            await self.session.flush()
            return appt

    async def _release_capacity(self, appt: Appointment, actor: User | None) -> None:
        """After a slot frees up, offer it to the earliest eligible waitlist entry."""
        appt_status = appt.status
        if appt_status not in BLOCKING_APPOINTMENT_STATUSES:
            settings = await self.biz.settings(appt.business_id)
            local_day = to_local(appt.start_at, settings.timezone).date()
            await self.waitlist.promote_for(appt.business_id, appt.service_id, local_day)

    async def change_status(
        self, appointment_id: int, new_status: AppointmentStatus, *,
        actor: User | None = None, reason: str | None = None,
        source: ChangeSource = ChangeSource.CUSTOMER,
    ) -> Appointment:
        actor = actor or self.actor
        appt = await self.get(appointment_id)
        business = await self.biz.get(appt.business_id)
        if business is None:
            raise NotFoundError("کسب‌وکار یافت نشد.")
        is_admin = await self.access.is_super_admin(actor)
        is_owner = await self.access.is_business_owner(appt.business_id, actor)
        is_customer = actor is not None and appt.user_id == actor.id

        if source == ChangeSource.CUSTOMER:
            if not is_customer and not is_admin:
                raise AccessDeniedError("به این رزرو دسترسی ندارید.")
        elif not (is_admin or is_owner):
            raise AccessDeniedError("اجازه تغییر وضعیت این رزرو را ندارید.")

        settings = await self.biz.settings(appt.business_id)
        if new_status == AppointmentStatus.CANCELLED_CUSTOMER and not is_admin and not is_owner:
            if not settings.allow_cancellation:
                raise PolicyError("لغو رزرو برای این کسب‌وکار غیرفعال است.")
            if (appt.start_at - utcnow()) < timedelta(hours=settings.cancel_min_hours):
                raise PolicyError(
                    f"لغو رزرو تا {settings.cancel_min_hours} ساعت قبل از نوبت امکان‌پذیر است."
                )
        if appt.status not in BLOCKING_APPOINTMENT_STATUSES and new_status in BLOCKING_APPOINTMENT_STATUSES:
            raise PolicyError("این رزرو قبلاً بسته شده است.")

        async with self._critical(appt.business_id, appt.start_at):
            old_status = appt.status
            appt.status = new_status
            if "cancelled" in new_status.value:
                appt.cancelled_at = utcnow()
                appt.cancel_reason = reason
            elif new_status == AppointmentStatus.REJECTED:
                appt.cancel_reason = reason
            if new_status not in BLOCKING_APPOINTMENT_STATUSES:
                await self.session.execute(
                    delete(AppointmentReminder).where(
                        AppointmentReminder.appointment_id == appt.id,
                        AppointmentReminder.status == ReminderStatus.PENDING,
                    )
                )
            self._add_history(appt, old_status, source, reason)
            event = {
                AppointmentStatus.CONFIRMED: "confirmed",
                AppointmentStatus.REJECTED: "rejected",
                AppointmentStatus.CANCELLED_CUSTOMER: "cancelled",
                AppointmentStatus.CANCELLED_BUSINESS: "cancelled",
                AppointmentStatus.COMPLETED: "completed",
            }.get(new_status)
            if event:
                await self._notify_parties(appt, business, event)
            await self.audit.record(actor=actor, action=f"appointment.status.{new_status.value}",
                                    entity_type="appointment", entity_id=appt.id,
                                    business_id=appt.business_id,
                                    details={"old": old_status.value, "reason": reason})
            await self.session.flush()
            await self._release_capacity(appt, actor)
            return appt

    async def cancel_by_customer(self, appointment_id: int, actor: User, *,
                                 reason: str | None = None) -> Appointment:
        return await self.change_status(
            appointment_id, AppointmentStatus.CANCELLED_CUSTOMER, actor=actor,
            reason=reason, source=ChangeSource.CUSTOMER,
        )

    async def reschedule(
        self, appointment_id: int, new_start_at: datetime, *,
        actor: User | None = None, reason: str | None = None,
        source: ChangeSource = ChangeSource.CUSTOMER,
    ) -> Appointment:
        actor = actor or self.actor
        appt = await self.get(appointment_id)
        business = await self.biz.get(appt.business_id)
        if not business:
            raise NotFoundError("کسب‌وکار یافت نشد.")
        settings = await self.biz.settings(appt.business_id)
        is_customer = actor is not None and appt.user_id == actor.id
        is_staff = (await self.access.is_super_admin(actor)
                    or await self.access.is_business_owner(appt.business_id, actor))
        if source == ChangeSource.CUSTOMER and not (is_customer or await self.access.is_super_admin(actor)):
            raise AccessDeniedError("به این رزرو دسترسی ندارید.")
        if source != ChangeSource.CUSTOMER and not is_staff:
            raise AccessDeniedError("اجازه تغییر زمان این رزرو را ندارید.")
        if appt.status not in BLOCKING_APPOINTMENT_STATUSES:
            raise PolicyError("فقط رزروهای فعال قابل تغییر زمان هستند.")
        if not is_staff:
            if not settings.allow_reschedule:
                raise PolicyError("تغییر زمان رزرو برای این کسب‌وکار غیرفعال است.")
            if appt.reschedule_count >= settings.max_reschedules:
                raise PolicyError("تعداد مجاز تغییر زمان رزرو به پایان رسیده است.")
            if (appt.start_at - utcnow()) < timedelta(hours=settings.reschedule_min_hours):
                raise PolicyError(
                    f"تغییر زمان تا {settings.reschedule_min_hours} ساعت قبل از نوبت امکان‌پذیر است."
                )
        service = await self.biz.service(appt.business_id, appt.service_id) if appt.service_id else None
        if not service:
            raise NotFoundError("خدمت مربوط به رزرو یافت نشد.")
        if new_start_at.tzinfo is None:
            raise ValidationError("زمان نامعتبر است.")

        async with self._critical(appt.business_id, appt.start_at, new_start_at):
                local_day = to_local(new_start_at, settings.timezone).date()
                slots = await self.schedule.generate_slots(
                    business, service, local_day, exclude_appointment_id=appt.id
                )
                if not any(s.start_at == new_start_at for s in slots):
                    raise BookingConflictError(
                        "زمان جدید پر شده است یا خارج از برنامه کاری است.",
                        alternatives=[s.start_at.isoformat() for s in slots[:4]],
                    )
                old_start = appt.start_at
                appt.start_at = new_start_at
                appt.end_at = new_start_at + timedelta(minutes=appt.duration_minutes)
                appt.reschedule_count += 1
                if source == ChangeSource.CUSTOMER and settings.reschedule_requires_approval and not is_staff:
                    appt.status = AppointmentStatus.PENDING
                self._add_history(appt, AppointmentStatus.CONFIRMED, source,
                                  f"{reason or 'تغییر زمان'} | از {old_start.isoformat()} به {new_start_at.isoformat()}")
                await self._schedule_reminders(appt, appt.business_id)
                await self._notify_parties(appt, business, "rescheduled")
                await self.audit.record(actor=actor, action="appointment.reschedule",
                                        entity_type="appointment", entity_id=appt.id,
                                        business_id=appt.business_id,
                                        details={"from": old_start.isoformat(), "to": new_start_at.isoformat()})
                await self.session.flush()
                # Offer the freed old slot to waitlist
                old_day = to_local(old_start, settings.timezone).date()
                await self.waitlist.promote_for(appt.business_id, appt.service_id, old_day)
        return appt

    async def add_note(self, appointment_id: int, actor: User, body: str,
                       *, is_internal: bool = True) -> None:
        appt = await self.get(appointment_id)
        await self.access.require_business_owner(appt.business_id, actor)
        body = (body or "").strip()
        if not body or len(body) > 4000:
            raise ValidationError("توضیحات نامعتبر است.")
        from app.database.models import AppointmentNote
        self.session.add(AppointmentNote(
            appointment_id=appointment_id, author_user_id=actor.id,
            body=body, is_internal=is_internal,
        ))
        if is_internal:
            appt = await self.get(appointment_id)
            appt.internal_note = body[:4000]
        await self.session.flush()

    async def create_hold(self, business_id: int, service_id: int, user: User,
                          start_at: datetime) -> AppointmentHold:
        """Temporarily reserve a free slot during checkout (auto-released on expiry)."""
        business = await self.biz.get(business_id)
        service = await self.biz.service(business_id, service_id)
        if not business or not service:
            raise NotFoundError("کسب‌وکار یا خدمت یافت نشد.")
        settings = await self.biz.settings(business_id)
        async with self._critical(business_id, start_at):
            local_day = to_local(start_at, settings.timezone).date()
            slots = await self.schedule.generate_slots(business, service, local_day)
            slot = next((s for s in slots if s.start_at == start_at), None)
            if not slot:
                raise BookingConflictError("این زمان پر شده است.",
                                           alternatives=[s.start_at.isoformat() for s in slots[:4]])
            hold = AppointmentHold(
                business_id=business_id, service_id=service_id, user_id=user.id,
                token=secure_token(16), start_at=slot.start_at, end_at=slot.end_at,
                expires_at=utcnow() + timedelta(minutes=max(1, settings.slot_hold_minutes)),
                status=HoldStatus.ACTIVE,
            )
            self.session.add(hold)
            await self.session.flush()
            return hold

    async def release_hold(self, token: str | None, actor: User | None = None) -> None:
        if not token:
            return
        hold = await self.appts.hold_by_token(token)
        if hold and hold.status == HoldStatus.ACTIVE and (actor is None or hold.user_id == actor.id):
            hold.status = HoldStatus.RELEASED
            await self.session.flush()

    async def expire_holds(self) -> int:
        expired = 0
        for hold in await self.appts.expired_holds():
            hold.status = HoldStatus.EXPIRED
            expired += 1
            settings = await self.biz.settings(hold.business_id)
            day = to_local(hold.start_at, settings.timezone).date()
            await self.waitlist.promote_for(hold.business_id, hold.service_id, day)
        if expired:
            await self.session.flush()
        return expired

    async def claim_waitlist_offer(self, entry_id: int, actor: User) -> Appointment:
        entry = await self.appts.waitlist_by_id(entry_id)
        if not entry or entry.user_id != actor.id:
            raise AccessDeniedError("به این پیشنهاد دسترسی ندارید.")
        if entry.status != WaitlistStatus.OFFERED or not entry.offered_hold_id:
            raise PolicyError("پیشنهاد منقضی شده یا قبلاً استفاده شده است.")
        hold = await self.session.get(AppointmentHold, entry.offered_hold_id)
        if not hold or hold.status != HoldStatus.ACTIVE or hold.expires_at <= utcnow():
            raise PolicyError("زمان نگهداری‌شده منقضی شده است.")
        appt = await self.create_booking(
            entry.business_id, service_id=entry.service_id, start_at=hold.start_at,
            customer_name=entry.customer_name, phone=entry.phone, actor=actor,
            source=BookingSource.WAITLIST, hold_token=hold.token,
        )
        entry.status = WaitlistStatus.BOOKED
        await self.session.flush()
        return appt

    async def booking_summary(self, appt: Appointment, *, include_rules: bool = False) -> str:
        business = await self.biz.get(appt.business_id)
        settings = await self.biz.settings(appt.business_id)
        local = to_local(appt.start_at, settings.timezone)
        date_text = jalali_date(local.date()) if local else "—"
        price = format_price(appt.price_snapshot, appt.price_display_snapshot)
        lines = [
            f"🏢 کسب‌وکار: {business.name if business else '—'}",
            f"🛎 خدمت: {appt.service_title_snapshot}",
            f"📅 تاریخ: {date_text}",
            f"🕒 ساعت: {format_time(local)} تا {format_time(local + timedelta(minutes=appt.duration_minutes) if local else None)} ({appt.duration_minutes} دقیقه)",
            f"💰 قیمت: {price}",
            f"👤 نام: {appt.customer_name}",
            f"📞 موبایل: {appt.phone}",
            f"📍 آدرس: {business.address if business and business.address else '—'}",
        ]
        if include_rules and business and business.booking_rules:
            lines += ["", "📌 قوانین رزرو:", business.booking_rules]
        return "\n".join(lines)
