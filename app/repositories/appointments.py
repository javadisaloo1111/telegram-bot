"""Appointment, customer profile, hold, reminder and waitlist queries."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from app.database.base import utcnow
from app.database.models import (
    Appointment,
    AppointmentHold,
    AppointmentNote,
    AppointmentReminder,
    AppointmentStatusHistory,
    Business,
    CustomerFavoriteBusiness,
    CustomerProfile,
    Waitlist,
)
from app.database.models.enums import (
    BLOCKING_APPOINTMENT_STATUSES,
    AppointmentStatus,
    HoldStatus,
    ReminderStatus,
    WaitlistStatus,
)


class AppointmentRepository:
    def __init__(self, session):
        self.session = session

    @property
    def is_postgres(self) -> bool:
        return self.session.bind is not None and self.session.bind.dialect.name == "postgresql"

    async def get(self, appointment_id: int) -> Appointment | None:
        return await self.session.get(Appointment, appointment_id)

    async def by_code(self, code: str) -> Appointment | None:
        return await self.session.scalar(select(Appointment).where(Appointment.public_code == code))

    async def by_user(self, user_id: int, *, upcoming: bool | None = None,
                      limit: int = 50, offset: int = 0) -> list[Appointment]:
        stmt = select(Appointment).where(Appointment.user_id == user_id).order_by(Appointment.start_at.desc())
        if upcoming is True:
            stmt = stmt.where(Appointment.start_at >= utcnow(),
                              Appointment.status.in_([AppointmentStatus.PENDING, AppointmentStatus.CONFIRMED]))
        elif upcoming is False:
            stmt = stmt.where(or_(
                Appointment.start_at < utcnow(),
                Appointment.status.not_in([AppointmentStatus.PENDING, AppointmentStatus.CONFIRMED]),
            ))
        return list((await self.session.execute(stmt.limit(limit).offset(offset))).scalars())

    async def by_business(
        self, business_id: int, *, start: datetime | None = None, end: datetime | None = None,
        statuses: list[AppointmentStatus] | None = None, query: str | None = None,
        service_id: int | None = None, limit: int = 100, offset: int = 0,
    ) -> list[Appointment]:
        stmt = select(Appointment).where(Appointment.business_id == business_id)
        if start:
            stmt = stmt.where(Appointment.start_at >= start)
        if end:
            stmt = stmt.where(Appointment.start_at < end)
        if statuses:
            stmt = stmt.where(Appointment.status.in_(statuses))
        if service_id:
            stmt = stmt.where(Appointment.service_id == service_id)
        if query:
            q = f"%{query.strip()}%"
            stmt = stmt.where(or_(
                Appointment.customer_name.ilike(q), Appointment.phone.ilike(q),
                Appointment.public_code.ilike(q), Appointment.service_title_snapshot.ilike(q),
            ))
        stmt = stmt.order_by(Appointment.start_at.desc()).limit(limit).offset(offset)
        return list((await self.session.execute(stmt)).scalars())

    async def all_bookings(
        self, *, business_id: int | None = None, city: str | None = None,
        status: AppointmentStatus | None = None, start: datetime | None = None,
        end: datetime | None = None, query: str | None = None,
        limit: int = 100, offset: int = 0,
    ) -> list[Appointment]:
        stmt = (
            select(Appointment)
            .join(Appointment.business)
            .options(selectinload(Appointment.business))
        )
        if business_id:
            stmt = stmt.where(Appointment.business_id == business_id)
        if city:
            stmt = stmt.where(Appointment.business.has(city=city))
        if status:
            stmt = stmt.where(Appointment.status == status)
        if start:
            stmt = stmt.where(Appointment.start_at >= start)
        if end:
            stmt = stmt.where(Appointment.start_at < end)
        if query:
            q = f"%{query.strip()}%"
            stmt = stmt.where(or_(
                Appointment.customer_name.ilike(q), Appointment.phone.ilike(q),
                Appointment.public_code.ilike(q), Appointment.service_title_snapshot.ilike(q),
            ))
        return list((await self.session.execute(
            stmt.order_by(Appointment.start_at.desc()).limit(limit).offset(offset)
        )).scalars().unique())

    async def count_all(self) -> int:
        return int(await self.session.scalar(select(func.count(Appointment.id)))) or 0

    async def count_in_range(self, start: datetime, end: datetime,
                             business_id: int | None = None) -> int:
        stmt = select(func.count(Appointment.id)).where(Appointment.start_at.between(start, end))
        if business_id:
            stmt = stmt.where(Appointment.business_id == business_id)
        return int(await self.session.scalar(stmt)) or 0

    async def count_status(self, status: AppointmentStatus, *,
                           business_id: int | None = None) -> int:
        stmt = select(func.count(Appointment.id)).where(Appointment.status == status)
        if business_id:
            stmt = stmt.where(Appointment.business_id == business_id)
        return int(await self.session.scalar(stmt)) or 0

    async def active_bookings_count(self, user_id: int | None, phone: str,
                                    business_id: int) -> int:
        stmt = select(func.count(Appointment.id)).where(
            Appointment.business_id == business_id,
            Appointment.status.in_(BLOCKING_APPOINTMENT_STATUSES),
            Appointment.start_at >= utcnow(),
        )
        if user_id is not None:
            stmt = stmt.where(or_(Appointment.user_id == user_id, Appointment.phone == phone))
        else:
            stmt = stmt.where(Appointment.phone == phone)
        return int(await self.session.scalar(stmt)) or 0

    async def overlapping(
        self, business_id: int, start_at: datetime, end_at: datetime, *,
        exclude_appointment_id: int | None = None,
    ) -> list[Appointment]:
        stmt = select(Appointment).where(
            Appointment.business_id == business_id,
            Appointment.status.in_(BLOCKING_APPOINTMENT_STATUSES),
            Appointment.start_at < end_at,
            Appointment.end_at > start_at,
        )
        if exclude_appointment_id is not None:
            stmt = stmt.where(Appointment.id != exclude_appointment_id)
        return list((await self.session.execute(stmt)).scalars())

    async def daily_queue_number(self, business_id: int, day_start: datetime, day_end: datetime) -> int:
        val = await self.session.scalar(
            select(func.coalesce(func.max(Appointment.queue_number), 0)).where(
                Appointment.business_id == business_id,
                Appointment.start_at >= day_start,
                Appointment.start_at < day_end,
            )
        )
        return int(val or 0) + 1

    async def history(self, appointment_id: int) -> list[AppointmentStatusHistory]:
        return list((await self.session.execute(
            select(AppointmentStatusHistory)
            .where(AppointmentStatusHistory.appointment_id == appointment_id)
            .order_by(AppointmentStatusHistory.created_at)
        )).scalars())

    async def notes(self, appointment_id: int) -> list[AppointmentNote]:
        return list((await self.session.execute(
            select(AppointmentNote).where(AppointmentNote.appointment_id == appointment_id)
            .order_by(AppointmentNote.created_at)
        )).scalars())

    async def profile_by_phone(self, business_id: int, phone: str) -> CustomerProfile | None:
        return await self.session.scalar(
            select(CustomerProfile).where(
                CustomerProfile.business_id == business_id, CustomerProfile.phone == phone,
                CustomerProfile.deleted_at.is_(None),
            )
        )

    async def profiles(self, business_id: int, *, query: str | None = None,
                       limit: int = 100, offset: int = 0) -> list[CustomerProfile]:
        stmt = select(CustomerProfile).where(
            CustomerProfile.business_id == business_id, CustomerProfile.deleted_at.is_(None)
        )
        if query:
            q = f"%{query.strip()}%"
            stmt = stmt.where(or_(CustomerProfile.full_name.ilike(q), CustomerProfile.phone.ilike(q)))
        return list((await self.session.execute(
            stmt.order_by(CustomerProfile.created_at.desc()).limit(limit).offset(offset)
        )).scalars())

    async def profile_stats(self, business_id: int, profile_id: int) -> dict:
        rows = list((await self.session.execute(
            select(Appointment).where(
                Appointment.business_id == business_id,
                Appointment.customer_profile_id == profile_id,
            )
        )).scalars())
        completed = [a for a in rows if a.status == AppointmentStatus.COMPLETED]
        cancelled = [a for a in rows if "cancelled" in a.status.value]
        no_show = [a for a in rows if a.status == AppointmentStatus.NO_SHOW]
        return {
            "total": len(rows),
            "completed": len(completed),
            "cancelled": len(cancelled),
            "no_show": len(no_show),
            "revenue": sum(a.price_snapshot or 0 for a in completed),
            "first": min((a.start_at for a in rows), default=None),
            "last": max((a.start_at for a in rows), default=None),
        }

    async def active_holds(self, business_id: int, start_at: datetime, end_at: datetime) -> list[AppointmentHold]:
        return list((await self.session.execute(
            select(AppointmentHold).where(
                AppointmentHold.business_id == business_id,
                AppointmentHold.status == HoldStatus.ACTIVE,
                AppointmentHold.expires_at > utcnow(),
                AppointmentHold.start_at < end_at,
                AppointmentHold.end_at > start_at,
            )
        )).scalars())

    async def expired_holds(self) -> list[AppointmentHold]:
        return list((await self.session.execute(
            select(AppointmentHold).where(
                AppointmentHold.status == HoldStatus.ACTIVE,
                AppointmentHold.expires_at <= utcnow(),
            ).limit(200)
        )).scalars())

    async def hold_by_token(self, token: str) -> AppointmentHold | None:
        return await self.session.scalar(select(AppointmentHold).where(AppointmentHold.token == token))

    async def pending_reminders(self, limit: int = 200) -> list[AppointmentReminder]:
        return list((await self.session.execute(
            select(AppointmentReminder)
            .where(
                AppointmentReminder.status == ReminderStatus.PENDING,
                AppointmentReminder.scheduled_at <= utcnow(),
            )
            .order_by(AppointmentReminder.scheduled_at)
            .limit(limit)
            .options(selectinload(AppointmentReminder.appointment))
        )).scalars())

    async def waitlist_entries(
        self, business_id: int, service_id: int | None, desired_date: date,
        *, statuses: list[WaitlistStatus] | None = None,
    ) -> list[Waitlist]:
        stmt = (
            select(Waitlist)
            .where(Waitlist.business_id == business_id, Waitlist.desired_date == desired_date)
            .order_by(Waitlist.created_at)
        )
        if service_id is not None:
            stmt = stmt.where(Waitlist.service_id == service_id)
        if statuses:
            stmt = stmt.where(Waitlist.status.in_(statuses))
        return list((await self.session.execute(stmt)).scalars())

    async def waitlist_by_id(self, waitlist_id: int) -> Waitlist | None:
        return await self.session.get(Waitlist, waitlist_id)

    async def favorite(self, user_id: int, business_id: int) -> CustomerFavoriteBusiness | None:
        return await self.session.scalar(
            select(CustomerFavoriteBusiness).where(
                CustomerFavoriteBusiness.user_id == user_id,
                CustomerFavoriteBusiness.business_id == business_id,
            )
        )

    async def favorites(self, user_id: int) -> list[CustomerFavoriteBusiness]:
        return list((await self.session.execute(
            select(CustomerFavoriteBusiness).where(CustomerFavoriteBusiness.user_id == user_id)
            .options(selectinload(CustomerFavoriteBusiness.business).selectinload(Business.category))
        )).scalars())
