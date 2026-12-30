"""Working hours, holidays, overrides and precise slot availability computation."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import delete, select

from app.database.base import utcnow
from app.database.models import (
    Business,
    BusinessHoliday,
    BusinessScheduleOverride,
    BusinessService,
    BusinessWorkingHour,
    BusinessWorkingInterval,
    User,
)
from app.repositories import AppointmentRepository, BusinessRepository
from app.services.access import AccessService
from app.services.audit_service import AuditService
from app.services.exceptions import ValidationError
from app.utils.persian import from_local, iranian_weekday, parse_time, to_local


@dataclass(frozen=True)
class Slot:
    start_at: datetime  # UTC
    end_at: datetime  # UTC
    capacity: int
    remaining: int


@dataclass(frozen=True)
class DayInterval:
    start_min: int
    end_min: int
    capacity: int
    step: int


def _minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def _parse_intervals(raw: list[dict[str, Any]]) -> list[tuple[time, time, int]]:
    result: list[tuple[time, time, int]] = []
    for item in raw:
        start = parse_time(str(item["start"])) if isinstance(item.get("start"), str) else item.get("start")
        end = parse_time(str(item["end"])) if isinstance(item.get("end"), str) else item.get("end")
        if not isinstance(start, time) or not isinstance(end, time):
            raise ValidationError("ساعت شروع یا پایان نامعتبر است. مثال: 09:00")
        if _minutes(end) <= _minutes(start):
            raise ValidationError("ساعت پایان باید بعد از ساعت شروع باشد.")
        cap = int(item.get("capacity") or 1)
        if not 1 <= cap <= 100:
            raise ValidationError("ظرفیت بازه نامعتبر است.")
        result.append((start, end, cap))
    if not result:
        raise ValidationError("حداقل یک بازه کاری وارد کنید.")
    result.sort(key=lambda x: _minutes(x[0]))
    for a, b in zip(result, result[1:], strict=False):
        if _minutes(b[0]) < _minutes(a[1]):
            raise ValidationError("بازه‌های کاری یک روز نباید با هم تداخل داشته باشند.")
    return result


class ScheduleService:
    def __init__(self, session, actor: User | None = None) -> None:
        self.session = session
        self.actor = actor
        self.biz = BusinessRepository(session)
        self.appts = AppointmentRepository(session)
        self.access = AccessService(session, actor)
        self.audit = AuditService(session)

    async def working_hours(self, business_id: int) -> list[BusinessWorkingHour]:
        return await self.biz.working_hours(business_id)

    async def set_weekday(
        self, business_id: int, weekday: int, *, is_active: bool,
        intervals: list[dict[str, Any]] | None = None,
        slot_interval_minutes: int = 30,
        break_start: time | None = None,
        break_end: time | None = None,
        capacity: int = 1,
    ) -> BusinessWorkingHour:
        await self.access.require_business_owner(business_id, self.actor)
        if not 0 <= weekday <= 6:
            raise ValidationError("روز هفته نامعتبر است.")
        if not 5 <= slot_interval_minutes <= 480:
            raise ValidationError("فاصله بین نوبت‌ها باید بین ۵ تا ۴۸۰ دقیقه باشد.")
        if not 1 <= capacity <= 100:
            raise ValidationError("ظرفیت نامعتبر است.")
        parsed = _parse_intervals(intervals) if is_active and intervals else []
        if break_start and break_end and _minutes(break_end) <= _minutes(break_start):
            raise ValidationError("ساعت پایان استراحت باید بعد از شروع استراحت باشد.")

        wh = await self.biz.working_hour(business_id, weekday)
        if wh is None:
            wh = BusinessWorkingHour(business_id=business_id, weekday=weekday)
            self.session.add(wh)
            await self.session.flush()
        wh.is_active = is_active
        wh.slot_interval_minutes = slot_interval_minutes
        wh.break_start = break_start
        wh.break_end = break_end
        wh.capacity = capacity
        wh.default_start = parsed[0][0] if parsed else None
        wh.default_end = parsed[-1][1] if parsed else None
        await self.session.execute(
            delete(BusinessWorkingInterval).where(BusinessWorkingInterval.working_hour_id == wh.id)
        )
        await self.session.flush()
        for idx, (start, end, cap) in enumerate(parsed):
            self.session.add(BusinessWorkingInterval(
                business_id=business_id, working_hour_id=wh.id,
                start_time=start, end_time=end, capacity=cap,
                sort_order=idx, is_active=True,
            ))
        await self.session.flush()
        await self.audit.record(actor=self.actor, action="schedule.set_weekday",
                                entity_type="business", entity_id=business_id,
                                business_id=business_id, details={"weekday": weekday, "active": is_active})
        return wh

    async def add_holiday(self, business_id: int, day: date, reason: str | None = None) -> BusinessHoliday:
        await self.access.require_business_owner(business_id, self.actor)
        existing = await self.session.scalar(
            select(BusinessHoliday).where(
                BusinessHoliday.business_id == business_id, BusinessHoliday.date == day
            )
        )
        if existing:
            existing.reason = reason
            await self.session.flush()
            return existing
        holiday = BusinessHoliday(business_id=business_id, date=day, reason=reason)
        self.session.add(holiday)
        await self.session.flush()
        await self.audit.record(actor=self.actor, action="schedule.add_holiday",
                                entity_type="business", entity_id=business_id,
                                business_id=business_id, details={"date": day.isoformat()})
        return holiday

    async def remove_holiday(self, business_id: int, day: date) -> None:
        await self.access.require_business_owner(business_id, self.actor)
        holiday = await self.session.scalar(
            select(BusinessHoliday).where(
                BusinessHoliday.business_id == business_id, BusinessHoliday.date == day
            )
        )
        if holiday:
            await self.session.delete(holiday)
            await self.session.flush()
            await self.audit.record(actor=self.actor, action="schedule.remove_holiday",
                                    entity_type="business", entity_id=business_id,
                                    business_id=business_id, details={"date": day.isoformat()})

    async def set_override(
        self, business_id: int, day: date, *, is_open: bool,
        intervals: list[dict[str, Any]] | None = None,
        block_online_booking: bool = False, reason: str | None = None,
    ) -> BusinessScheduleOverride:
        await self.access.require_business_owner(business_id, self.actor)
        parsed = _parse_intervals(intervals) if is_open and intervals else None
        override = await self.biz.override_for(business_id, day)
        if override is None:
            override = BusinessScheduleOverride(business_id=business_id, date=day)
            self.session.add(override)
        override.is_open = is_open
        override.block_online_booking = block_online_booking
        override.reason = reason
        override.intervals = (
            [{"start": s.strftime("%H:%M"), "end": e.strftime("%H:%M"), "capacity": c}
             for s, e, c in parsed] if parsed else None
        )
        await self.session.flush()
        await self.audit.record(actor=self.actor, action="schedule.set_override",
                                entity_type="business", entity_id=business_id,
                                business_id=business_id, details={"date": day.isoformat(), "open": is_open})
        return override

    async def remove_override(self, business_id: int, day: date) -> None:
        await self.access.require_business_owner(business_id, self.actor)
        override = await self.biz.override_for(business_id, day)
        if override:
            await self.session.delete(override)
            await self.session.flush()

    async def day_intervals(self, business: Business, day: date) -> list[DayInterval]:
        """Resolve effective working intervals for a business-local date."""
        holidays = await self.biz.holidays(business.id, day, day)
        if holidays:
            return []
        override = await self.biz.override_for(business.id, day)
        if override:
            if not override.is_open or override.block_online_booking:
                return []
            step = 30
            if override.intervals:
                parsed = _parse_intervals(override.intervals)
                return [DayInterval(_minutes(s), _minutes(e), cap, step) for s, e, cap in parsed]
            # Open override with no custom intervals -> fall through to weekday template
        wh = await self.biz.working_hour(business.id, iranian_weekday(day))
        if wh is None or not wh.is_active or not wh.intervals:
            return []
        step = max(5, wh.slot_interval_minutes)
        intervals: list[DayInterval] = []
        for iv in [i for i in wh.intervals if i.is_active]:
            start_min, end_min = _minutes(iv.start_time), _minutes(iv.end_time)
            cap = min(iv.capacity, wh.capacity)
            if wh.break_start and wh.break_end:
                bs, be = _minutes(wh.break_start), _minutes(wh.break_end)
                if bs > start_min and be < end_min:
                    intervals.append(DayInterval(start_min, bs, cap, step))
                    intervals.append(DayInterval(be, end_min, cap, step))
                    continue
            intervals.append(DayInterval(start_min, end_min, cap, step))
        return intervals

    async def generate_slots(
        self, business: Business, service: BusinessService, day: date, *,
        now_utc: datetime | None = None, exclude_appointment_id: int | None = None,
        respect_lead_time: bool = True, exclude_hold_token: str | None = None,
    ) -> list[Slot]:
        """Compute truly available slots with capacity, overlaps, holds and policy checks."""
        settings = await self.biz.settings(business.id)
        now = now_utc or utcnow()
        tz = settings.timezone
        local_now = to_local(now, tz)
        if local_now is None:
            return []
        if not settings.allow_online_booking or business.status.value not in ("active",):
            return []
        if day < local_now.date():
            return []
        if (day - local_now.date()).days > settings.max_advance_days:
            return []
        if day == local_now.date() and not settings.same_day_booking_allowed:
            return []
        override = await self.biz.override_for(business.id, day)
        if override and override.block_online_booking:
            return []
        intervals = await self.day_intervals(business, day)
        if not intervals:
            return []

        duration = service.duration_minutes
        buffer_min = service.buffer_after_minutes + settings.buffer_between_services_minutes
        total_duration = duration + buffer_min
        slots: list[Slot] = []
        seen: set[datetime] = set()

        for iv in intervals:
            cursor = iv.start_min
            while cursor + total_duration <= iv.end_min:
                local_start = datetime.combine(day, time(cursor // 60, cursor % 60))
                start_utc = from_local(local_start, tz)
                end_utc = start_utc + timedelta(minutes=total_duration)
                if respect_lead_time and start_utc < now + timedelta(minutes=settings.min_lead_minutes):
                    cursor += iv.step
                    continue
                if start_utc in seen:
                    cursor += iv.step
                    continue
                seen.add(start_utc)
                appts = await self.appts.overlapping(
                    business.id, start_utc, end_utc, exclude_appointment_id=exclude_appointment_id
                )
                holds = await self.appts.active_holds(business.id, start_utc, end_utc)
                if exclude_hold_token:
                    holds = [h for h in holds if h.token != exclude_hold_token]
                # Appointments of the same customer rescheduling should not block themselves
                overlap_count = len(appts) + len(holds)
                service_overlap = sum(
                    1 for a in appts if a.service_id == service.id
                ) + sum(1 for h in holds if h.service_id == service.id)
                capacity = min(iv.capacity, service.capacity)
                remaining = min(capacity - overlap_count, service.capacity - service_overlap)
                if remaining > 0:
                    slots.append(Slot(
                        start_at=start_utc,
                        end_at=start_utc + timedelta(minutes=duration),
                        capacity=capacity, remaining=remaining,
                    ))
                cursor += iv.step
        return slots

    async def available_dates(
        self, business: Business, service: BusinessService, *, days: int = 45,
        limit: int = 14, now_utc: datetime | None = None,
    ) -> list[date]:
        now = now_utc or utcnow()
        local_now = to_local(now, (await self.biz.settings(business.id)).timezone)
        start = local_now.date() if local_now else now.date()
        result: list[date] = []
        for offset in range(days):
            day = start + timedelta(days=offset)
            slots = await self.generate_slots(business, service, day, now_utc=now)
            if slots:
                result.append(day)
                if len(result) >= limit:
                    break
        return result

    @staticmethod
    async def text_summary(business: Business, hours: list[BusinessWorkingHour]) -> str:
        from app.utils.persian import WEEKDAYS_FA, format_time
        lines = []
        for wh in sorted(hours, key=lambda x: x.weekday):
            label = WEEKDAYS_FA[wh.weekday]
            if not wh.is_active or not wh.intervals:
                lines.append(f"• {label}: تعطیل")
                continue
            parts = [
                f"{format_time(iv.start_time)}–{format_time(iv.end_time)} (ظرفیت {iv.capacity})"
                for iv in wh.intervals if iv.is_active
            ]
            extra = f" | استراحت {format_time(wh.break_start)}–{format_time(wh.break_end)}" if wh.break_start else ""
            lines.append(f"• {label}: {'، '.join(parts)}{extra}")
        return "\n".join(lines)
