"""Business & super-admin analytics with CSV/Excel export rows."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select

from app.database.base import utcnow
from app.database.models import (
    Appointment,
    User,
)
from app.database.models.enums import AppointmentStatus
from app.repositories import AppointmentRepository, BusinessRepository
from app.services.access import AccessService
from app.services.exceptions import ValidationError
from app.utils.export import to_csv, to_excel
from app.utils.persian import (
    format_time,
    jalali_date,
    jalali_datetime,
    to_local,
)


def _window(period: str, start: datetime | None = None, end: datetime | None = None) -> tuple[datetime, datetime]:
    now = utcnow()
    # Booking reports include future scheduled appointments in the window.
    if period == "day":
        s = now.replace(hour=0, minute=0, second=0, microsecond=0)
        return s, s + timedelta(days=1)
    if period == "week":
        s = (now - timedelta(days=7)).replace(hour=0, minute=0, second=0, microsecond=0)
        return s, now + timedelta(days=7)
    if period == "month":
        s = (now - timedelta(days=30)).replace(hour=0, minute=0, second=0, microsecond=0)
        return s, now + timedelta(days=60)
    if period == "year":
        s = (now - timedelta(days=365)).replace(hour=0, minute=0, second=0, microsecond=0)
        return s, now + timedelta(days=60)
    if period == "custom" and start and end:
        return start, end
    return now - timedelta(days=30), now + timedelta(days=60)


class ReportService:
    def __init__(self, session, actor: User | None = None) -> None:
        self.session = session
        self.actor = actor
        self.appts = AppointmentRepository(session)
        self.biz = BusinessRepository(session)
        self.access = AccessService(session, actor)

    async def business_report(self, business_id: int, *, period: str = "month",
                              start: datetime | None = None,
                              end: datetime | None = None) -> dict[str, Any]:
        await self.access.require_business_owner(business_id, self.actor)
        business = await self.biz.get(business_id)
        settings = await self.biz.settings(business_id)
        tz = settings.timezone
        win_start, win_end = _window(period, start, end)
        today_start = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        rows = list((await self.session.execute(
            select(Appointment).where(Appointment.business_id == business_id)
        )).scalars())
        period_rows = [a for a in rows if win_start <= a.start_at < win_end]
        today_rows = [a for a in rows if a.start_at >= today_start]
        completed = [a for a in rows if a.status == AppointmentStatus.COMPLETED]
        cancelled = [a for a in rows if "cancelled" in a.status.value or a.status == AppointmentStatus.REJECTED]
        no_show = [a for a in rows if a.status == AppointmentStatus.NO_SHOW]
        profiles = await self.appts.profiles(business_id, limit=10000)
        loyal = 0
        for p in profiles:
            if (await self.appts.profile_stats(business_id, p.id))["completed"] >= 3:
                loyal += 1
        new_customers = sum(1 for p in profiles if p.created_at >= win_start)
        hours = Counter(to_local(a.start_at, tz).hour for a in period_rows if to_local(a.start_at, tz))
        days = Counter(to_local(a.start_at, tz).weekday() for a in period_rows if to_local(a.start_at, tz))
        services = Counter(a.service_title_snapshot for a in period_rows)
        link_stats = await self.biz.link_stats(business_id)
        def rate(n, d):
            return round(100 * n / d, 1) if d else 0.0
        return {
            "business": business.name if business else "—",
            "today": len(today_rows), "period": len(period_rows),
            "new_customers": new_customers, "loyal_customers": loyal,
            "total_customers": len(profiles),
            "top_services": services.most_common(5),
            "busy_hours": [(f"{h:02d}:00", c) for h, c in hours.most_common(5)],
            "busy_days": [(c, n) for c, n in days.most_common(5)],
            "cancel_rate": rate(len(cancelled), len(rows)),
            "no_show_rate": rate(len(no_show), len(rows)),
            "booked_amount": sum(a.price_snapshot or 0 for a in period_rows),
            "completed_amount": sum(a.price_snapshot or 0 for a in completed),
            **link_stats,
        }

    async def admin_report(self, *, period: str = "month",
                           start: datetime | None = None,
                           end: datetime | None = None) -> dict[str, Any]:
        await self.access.require_super_admin()
        win_start, win_end = _window(period, start, end)
        all_users = list((await self.session.execute(select(User))).scalars())
        businesses = await self.biz.list(limit=10000)
        appts = list((await self.session.execute(select(Appointment))).scalars())
        period_appts = [a for a in appts if win_start <= a.start_at < win_end]
        biz_map = {b.id: b for b in businesses}
        by_category = Counter((b.category_label if b else "—") for a in period_appts
                              if (b := biz_map.get(a.business_id)))
        by_city = Counter((b.city or "—") for a in period_appts if (b := biz_map.get(a.business_id)))
        by_business = Counter(biz_map[a.business_id].name if a.business_id in biz_map else "—"
                              for a in period_appts)
        by_service = Counter(a.service_title_snapshot for a in period_appts)
        cancelled = [a for a in appts if "cancelled" in a.status.value or a.status == AppointmentStatus.REJECTED]
        no_show = [a for a in appts if a.status == AppointmentStatus.NO_SHOW]
        def rate(n, d):
            return round(100 * n / d, 1) if d else 0.0
        daily = Counter(jalali_date(a.start_at.date(), digits=False) for a in period_appts)
        return {
            "users": len(all_users),
            "new_users": sum(1 for u in all_users if win_start <= u.created_at < win_end),
            "businesses": len(businesses),
            "new_businesses": sum(1 for b in businesses if win_start <= b.created_at < win_end),
            "active_businesses": sum(1 for b in businesses if b.status.value == "active"),
            "inactive_businesses": sum(1 for b in businesses if b.status.value in ("inactive", "blocked")),
            "appointments": len(appts), "period_appointments": len(period_appts),
            "completed": sum(1 for a in appts if a.status == AppointmentStatus.COMPLETED),
            "cancel_rate": rate(len(cancelled), len(appts)),
            "no_show_rate": rate(len(no_show), len(appts)),
            "by_category": by_category.most_common(8),
            "by_city": by_city.most_common(8),
            "top_businesses": by_business.most_common(8),
            "top_services": by_service.most_common(8),
            "daily": sorted(daily.items())[-14:],
        }

    async def dashboard(self) -> dict[str, Any]:
        """Super-admin dashboard counters."""
        await self.access.require_super_admin()
        now = utcnow()
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        from app.database.models import BusinessOwner
        from app.database.models.enums import UserRole as UR
        users = list((await self.session.execute(select(User))).scalars())
        businesses = await self.biz.list(limit=100000)
        appts = list((await self.session.execute(select(Appointment))).scalars())
        owner_ids = set((await self.session.execute(select(BusinessOwner.user_id))).scalars())
        cancelled = [a for a in appts if "cancelled" in a.status.value or a.status == AppointmentStatus.REJECTED]
        completed = [a for a in appts if a.status == AppointmentStatus.COMPLETED]
        attendance_denom = len(completed) + len([a for a in appts if a.status == AppointmentStatus.NO_SHOW])
        return {
            "users": len(users),
            "owners": len(owner_ids),
            "customers": sum(1 for u in users if UR.CUSTOMER in u.role_set),
            "active_biz": sum(1 for b in businesses if b.status.value == "active"),
            "pending_biz": sum(1 for b in businesses if b.status.value == "pending"),
            "blocked_biz": sum(1 for b in businesses if b.status.value == "blocked"),
            "bookings": len(appts),
            "today_bookings": sum(1 for a in appts if a.start_at >= start),
            "completed": len(completed),
            "cancelled": len(cancelled),
            "new_users": sum(1 for u in users if u.created_at >= start),
            "new_biz": sum(1 for b in businesses if b.created_at >= start),
            "cancel_rate": round(100 * len(cancelled) / len(appts), 1) if appts else 0.0,
            "attendance_rate": round(100 * len(completed) / attendance_denom, 1) if attendance_denom else 0.0,
            "by_business": Counter(
                next((b.name for b in businesses if b.id == a.business_id), "—")
                for a in appts
            ).most_common(10),
        }

    async def export_business_bookings(self, business_id: int, *, fmt: str = "csv") -> tuple[bytes, str]:
        await self.access.require_business_owner(business_id, self.actor)
        business = await self.biz.get(business_id)
        settings = await self.biz.settings(business_id)
        rows = await self.appts.by_business(business_id, limit=100000)
        data = [{
            "کد پیگیری": a.public_code,
            "تاریخ": jalali_date(to_local(a.start_at, settings.timezone).date()),
            "ساعت": format_time(to_local(a.start_at, settings.timezone)),
            "خدمت": a.service_title_snapshot,
            "نام مشتری": a.customer_name,
            "موبایل": a.phone,
            "مبلغ (تومان)": a.price_snapshot or "",
            "وضعیت": a.status.value,
            "زمان ثبت": jalali_datetime(a.created_at, settings.timezone),
        } for a in rows]
        return await self._export(data, f"bookings_{business.name if business else business_id}", fmt)

    async def export_business_customers(self, business_id: int, *, fmt: str = "csv") -> tuple[bytes, str]:
        await self.access.require_business_owner(business_id, self.actor)
        profiles = await self.appts.profiles(business_id, limit=100000)
        data = []
        for p in profiles:
            stats = await self.appts.profile_stats(business_id, p.id)
            data.append({
                "نام": p.full_name, "موبایل": p.phone,
                "تاریخ اولین رزرو": jalali_date(stats["first"].date()) if stats["first"] else "—",
                "تاریخ آخرین رزرو": jalali_date(stats["last"].date()) if stats["last"] else "—",
                "تعداد رزرو": stats["total"], "مراجعه موفق": stats["completed"],
                "لغو": stats["cancelled"], "عدم مراجعه": stats["no_show"],
                "مجموع مبلغ": stats["revenue"], "توضیحات": p.notes or "",
            })
        return await self._export(data, f"customers_{business_id}", fmt)

    async def export_admin_bookings(self, *, fmt: str = "csv",
                                    business_id: int | None = None) -> tuple[bytes, str]:
        await self.access.require_super_admin()
        rows = await self.appts.all_bookings(business_id=business_id, limit=100000)
        biz_names = {b.id: b.name for b in await self.biz.list(limit=100000)}
        data = [{
            "کسب‌وکار": biz_names.get(a.business_id, "—"),
            "کد پیگیری": a.public_code, "خدمت": a.service_title_snapshot,
            "تاریخ": jalali_date(to_local(a.start_at).date()),
            "ساعت": format_time(to_local(a.start_at)),
            "نام مشتری": a.customer_name, "موبایل": a.phone,
            "مبلغ": a.price_snapshot or "", "وضعیت": a.status.value,
            "منبع": a.source.value,
        } for a in rows]
        return await self._export(data, "all_bookings", fmt)

    @staticmethod
    async def _export(data: list[dict], title: str, fmt: str) -> tuple[bytes, str]:
        if fmt == "excel":
            return to_excel(data, title)
        if fmt == "csv":
            return to_csv(data, title)
        raise ValidationError("فرمت خروجی نامعتبر است. فقط CSV یا Excel پشتیبانی می‌شود.")
