"""Businesses, categories, services, schedule, settings and public links."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from app.database.base import utcnow
from app.database.models import (
    Business,
    BusinessCategory,
    BusinessHoliday,
    BusinessImage,
    BusinessLinkVisit,
    BusinessOwner,
    BusinessPublicLink,
    BusinessScheduleOverride,
    BusinessService,
    BusinessServiceCategory,
    BusinessSetting,
    BusinessSocialLink,
    BusinessWorkingHour,
)
from app.database.models.enums import BusinessStatus


class BusinessRepository:
    def __init__(self, session):
        self.session = session

    async def get(self, business_id: int, *, include_deleted: bool = False) -> Business | None:
        stmt = (
            select(Business)
            .where(Business.id == business_id)
            .options(selectinload(Business.category), selectinload(Business.settings))
        )
        if not include_deleted:
            stmt = stmt.where(Business.deleted_at.is_(None))
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_by_public_id(self, public_id: str) -> Business | None:
        stmt = (
            select(Business)
            .where(Business.public_id == public_id, Business.deleted_at.is_(None))
            .options(selectinload(Business.category), selectinload(Business.settings))
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def by_token(self, token: str) -> BusinessPublicLink | None:
        stmt = (
            select(BusinessPublicLink)
            .where(BusinessPublicLink.token == token, BusinessPublicLink.is_active.is_(True))
            .options(selectinload(BusinessPublicLink.business).selectinload(Business.settings),
                     selectinload(BusinessPublicLink.business).selectinload(Business.category))
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def by_owner(self, user_id: int, *, include_inactive: bool = True) -> list[Business]:
        stmt = (
            select(Business)
            .where(Business.owner_user_id == user_id, Business.deleted_at.is_(None))
            .options(selectinload(Business.category), selectinload(Business.settings))
            .order_by(Business.created_at.desc())
        )
        if not include_inactive:
            stmt = stmt.where(Business.status == BusinessStatus.ACTIVE)
        return list((await self.session.execute(stmt)).scalars().unique())

    async def owned_by_user(self, user_id: int, business_id: int) -> Business | None:
        """Tenant-safe ownership check (owner table OR primary owner field)."""
        stmt = (
            select(Business)
            .join(BusinessOwner, BusinessOwner.business_id == Business.id)
            .where(
                Business.id == business_id,
                Business.deleted_at.is_(None),
                BusinessOwner.user_id == user_id,
                BusinessOwner.can_manage.is_(True),
            )
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list(
        self, *, status: BusinessStatus | None = None, city: str | None = None,
        category_id: int | None = None, query: str | None = None,
        limit: int = 50, offset: int = 0,
    ) -> list[Business]:
        stmt = (
            select(Business)
            .where(Business.deleted_at.is_(None))
            .options(selectinload(Business.category), selectinload(Business.settings))
            .order_by(Business.id.desc())
        )
        if status:
            stmt = stmt.where(Business.status == status)
        if city:
            stmt = stmt.where(Business.city.ilike(f"%{city}%"))
        if category_id:
            stmt = stmt.where(Business.category_id == category_id)
        if query:
            q = f"%{query.strip()}%"
            stmt = stmt.where(or_(Business.name.ilike(q), Business.owner_name.ilike(q),
                                  Business.phone.ilike(q), Business.public_id.ilike(q)))
        stmt = stmt.limit(limit).offset(offset)
        return list((await self.session.execute(stmt)).scalars().unique())

    async def count(self, *, status: BusinessStatus | None = None,
                    since: object | None = None) -> int:
        stmt = select(func.count(Business.id)).where(Business.deleted_at.is_(None))
        if status:
            stmt = stmt.where(Business.status == status)
        if since:
            stmt = stmt.where(Business.created_at >= since)
        return int(await self.session.scalar(stmt)) or 0

    async def categories(self, *, active_only: bool = False) -> list[BusinessCategory]:
        stmt = select(BusinessCategory).where(BusinessCategory.deleted_at.is_(None))
        if active_only:
            stmt = stmt.where(BusinessCategory.is_active.is_(True))
        return list((await self.session.execute(stmt.order_by(BusinessCategory.sort_order, BusinessCategory.id))).scalars())

    async def category(self, category_id: int) -> BusinessCategory | None:
        return await self.session.get(BusinessCategory, category_id)

    async def settings(self, business_id: int) -> BusinessSetting:
        setting = await self.session.scalar(select(BusinessSetting).where(BusinessSetting.business_id == business_id))
        if setting is None:
            setting = BusinessSetting(business_id=business_id)
            self.session.add(setting)
            await self.session.flush()
        return setting

    async def services(self, business_id: int, *, active_only: bool = False) -> list[BusinessService]:
        stmt = (
            select(BusinessService)
            .where(BusinessService.business_id == business_id, BusinessService.deleted_at.is_(None))
            .order_by(BusinessService.sort_order, BusinessService.id)
        )
        if active_only:
            stmt = stmt.where(BusinessService.is_active.is_(True), BusinessService.online_booking.is_(True))
        return list((await self.session.execute(stmt)).scalars().unique())

    async def service(self, business_id: int, service_id: int) -> BusinessService | None:
        res = await self.session.execute(
            select(BusinessService).where(
                BusinessService.id == service_id,
                BusinessService.business_id == business_id,
                BusinessService.deleted_at.is_(None),
            )
        )
        return res.scalar_one_or_none()

    async def service_categories(self, business_id: int) -> list[BusinessServiceCategory]:
        return list((await self.session.execute(
            select(BusinessServiceCategory).where(
                BusinessServiceCategory.business_id == business_id,
                BusinessServiceCategory.deleted_at.is_(None),
            ).order_by(BusinessServiceCategory.sort_order)
        )).scalars())

    async def working_hours(self, business_id: int) -> list[BusinessWorkingHour]:
        return list((await self.session.execute(
            select(BusinessWorkingHour).where(BusinessWorkingHour.business_id == business_id)
            .order_by(BusinessWorkingHour.weekday)
            .options(selectinload(BusinessWorkingHour.intervals))
        )).scalars().unique())

    async def working_hour(self, business_id: int, weekday: int) -> BusinessWorkingHour | None:
        res = await self.session.execute(
            select(BusinessWorkingHour).where(
                BusinessWorkingHour.business_id == business_id,
                BusinessWorkingHour.weekday == weekday,
            ).options(selectinload(BusinessWorkingHour.intervals))
        )
        return res.scalar_one_or_none()

    async def holidays(self, business_id: int, start: date, end: date) -> list[BusinessHoliday]:
        return list((await self.session.execute(
            select(BusinessHoliday).where(
                BusinessHoliday.business_id == business_id,
                BusinessHoliday.date.between(start, end),
            )
        )).scalars())

    async def overrides(self, business_id: int, start: date, end: date) -> list[BusinessScheduleOverride]:
        return list((await self.session.execute(
            select(BusinessScheduleOverride).where(
                BusinessScheduleOverride.business_id == business_id,
                BusinessScheduleOverride.date.between(start, end),
            )
        )).scalars())

    async def override_for(self, business_id: int, day: date) -> BusinessScheduleOverride | None:
        return await self.session.scalar(
            select(BusinessScheduleOverride).where(
                BusinessScheduleOverride.business_id == business_id,
                BusinessScheduleOverride.date == day,
            )
        )

    async def active_link(self, business_id: int) -> BusinessPublicLink | None:
        res = await self.session.execute(
            select(BusinessPublicLink).where(
                BusinessPublicLink.business_id == business_id,
                BusinessPublicLink.is_active.is_(True),
            ).order_by(BusinessPublicLink.created_at.desc())
        )
        return res.scalar_one_or_none()

    async def links(self, business_id: int) -> list[BusinessPublicLink]:
        return list((await self.session.execute(
            select(BusinessPublicLink).where(BusinessPublicLink.business_id == business_id)
            .order_by(BusinessPublicLink.created_at.desc())
        )).scalars())

    async def record_visit(self, link: BusinessPublicLink, telegram_id: int, user_id: int | None) -> BusinessLinkVisit:
        seen = await self.session.scalar(
            select(BusinessLinkVisit.id).where(
                BusinessLinkVisit.business_id == link.business_id,
                BusinessLinkVisit.telegram_id == telegram_id,
            ).limit(1)
        )
        visit = BusinessLinkVisit(
            link_id=link.id, business_id=link.business_id,
            telegram_id=telegram_id, user_id=user_id, is_unique_visitor=seen is None,
        )
        self.session.add(visit)
        await self.session.flush()
        return visit

    async def link_stats(self, business_id: int, link_id: int | None = None) -> dict[str, int]:
        stmt = select(BusinessLinkVisit).where(BusinessLinkVisit.business_id == business_id)
        if link_id:
            stmt = stmt.where(BusinessLinkVisit.link_id == link_id)
        visits = list((await self.session.execute(stmt)).scalars())
        from app.database.models import Appointment
        from app.database.models.enums import BookingSource
        bookings = int(await self.session.scalar(
            select(func.count(Appointment.id)).where(
                Appointment.business_id == business_id,
                Appointment.source.in_([BookingSource.DEEP_LINK, BookingSource.WAITLIST]),
            )
        )) or 0
        return {
            "visits": len(visits),
            "unique": sum(1 for v in visits if v.is_unique_visitor),
            "bookings": bookings,
        }

    async def images(self, business_id: int) -> list[BusinessImage]:
        return list((await self.session.execute(
            select(BusinessImage).where(
                BusinessImage.business_id == business_id, BusinessImage.deleted_at.is_(None)
            ).order_by(BusinessImage.sort_order, BusinessImage.id)
        )).scalars())

    async def social_links(self, business_id: int) -> list[BusinessSocialLink]:
        return list((await self.session.execute(
            select(BusinessSocialLink).where(BusinessSocialLink.business_id == business_id)
        )).scalars())

    async def ensure_owner_link(self, business: Business) -> None:
        exists = await self.session.scalar(
            select(BusinessOwner.id).where(
                BusinessOwner.business_id == business.id,
                BusinessOwner.user_id == business.owner_user_id,
            )
        )
        if not exists:
            self.session.add(BusinessOwner(
                business_id=business.id, user_id=business.owner_user_id, is_primary=True
            ))
            await self.session.flush()

    async def recent(self, days: int = 30) -> list[Business]:
        return list((await self.session.execute(
            select(Business).where(
                Business.created_at >= utcnow() - timedelta(days=days),
                Business.deleted_at.is_(None),
            )
        )).scalars())
