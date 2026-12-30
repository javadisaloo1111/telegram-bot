"""Service catalog and service categories CRUD with logical delete."""
from __future__ import annotations

from typing import Any

from app.database.base import utcnow
from app.database.models import BusinessService, BusinessServiceCategory, User
from app.repositories import BusinessRepository
from app.services.access import AccessService
from app.services.audit_service import AuditService
from app.services.exceptions import NotFoundError, ValidationError
from app.utils.persian import format_price


class ServiceCatalog:
    def __init__(self, session, actor: User | None = None) -> None:
        self.session = session
        self.actor = actor
        self.biz = BusinessRepository(session)
        self.access = AccessService(session, actor)
        self.audit = AuditService(session)

    async def list(self, business_id: int, *, active_only: bool = False) -> list[BusinessService]:
        return await self.biz.services(business_id, active_only=active_only)

    async def get(self, business_id: int, service_id: int) -> BusinessService:
        service = await self.biz.service(business_id, service_id)
        if not service:
            raise NotFoundError("خدمت یافت نشد.")
        return service

    @staticmethod
    def _validate(data: dict[str, Any]) -> dict[str, Any]:
        title = (data.get("title") or "").strip()
        if not title or len(title) > 180:
            raise ValidationError("عنوان خدمت را وارد کنید (حداکثر ۱۸۰ کاراکتر).")
        duration = int(data.get("duration_minutes") or 30)
        if not 5 <= duration <= 600:
            raise ValidationError("مدت زمان خدمت باید بین ۵ تا ۶۰۰ دقیقه باشد.")
        capacity = int(data.get("capacity") or 1)
        if not 1 <= capacity <= 50:
            raise ValidationError("ظرفیت باید بین ۱ تا ۵۰ باشد.")
        buffer = int(data.get("buffer_after_minutes") or 0)
        if not 0 <= buffer <= 240:
            raise ValidationError("زمان استراحت باید بین ۰ تا ۲۴۰ دقیقه باشد.")
        mode = data.get("price_display_mode") or "fixed"
        if mode not in ("fixed", "call", "negotiable"):
            raise ValidationError("حالت نمایش قیمت نامعتبر است.")
        price = data.get("price")
        if mode == "fixed":
            if price in (None, ""):
                raise ValidationError("برای خدمت با قیمت ثابت، مبلغ را وارد کنید.")
            price = int(price)
            if price < 0 or price > 10**12:
                raise ValidationError("مبلغ نامعتبر است.")
        else:
            price = None
        return {
            "title": title,
            "description": (data.get("description") or None),
            "category_id": data.get("category_id"),
            "duration_minutes": duration,
            "price": price,
            "price_display_mode": mode,
            "photo_file_id": data.get("photo_file_id"),
            "buffer_after_minutes": buffer,
            "capacity": capacity,
            "is_active": bool(data.get("is_active", True)),
            "online_booking": bool(data.get("online_booking", True)),
            "sort_order": int(data.get("sort_order") or 0),
        }

    async def create(self, business_id: int, data: dict[str, Any]) -> BusinessService:
        await self.access.require_business_owner(business_id, self.actor)
        clean = self._validate(data)
        service = BusinessService(business_id=business_id, **clean)
        self.session.add(service)
        await self.session.flush()
        await self.audit.record(actor=self.actor, action="service.create", entity_type="service",
                                entity_id=service.id, business_id=business_id,
                                details={"title": service.title})
        return service

    async def update(self, business_id: int, service_id: int, data: dict[str, Any]) -> BusinessService:
        await self.access.require_business_owner(business_id, self.actor)
        service = await self.get(business_id, service_id)
        merged = {
            "title": data.get("title", service.title),
            "description": data.get("description", service.description),
            "category_id": data.get("category_id", service.category_id),
            "duration_minutes": data.get("duration_minutes", service.duration_minutes),
            "price": data.get("price", service.price),
            "price_display_mode": data.get("price_display_mode", service.price_display_mode),
            "photo_file_id": data.get("photo_file_id", service.photo_file_id),
            "buffer_after_minutes": data.get("buffer_after_minutes", service.buffer_after_minutes),
            "capacity": data.get("capacity", service.capacity),
            "is_active": data.get("is_active", service.is_active),
            "online_booking": data.get("online_booking", service.online_booking),
            "sort_order": data.get("sort_order", service.sort_order),
        }
        clean = self._validate(merged)
        for key, value in clean.items():
            setattr(service, key, value)
        await self.session.flush()
        await self.audit.record(actor=self.actor, action="service.update", entity_type="service",
                                entity_id=service.id, business_id=business_id)
        return service

    async def toggle_active(self, business_id: int, service_id: int) -> BusinessService:
        await self.access.require_business_owner(business_id, self.actor)
        service = await self.get(business_id, service_id)
        service.is_active = not service.is_active
        await self.session.flush()
        await self.audit.record(actor=self.actor, action="service.toggle", entity_type="service",
                                entity_id=service.id, business_id=business_id,
                                details={"is_active": service.is_active})
        return service

    async def soft_delete(self, business_id: int, service_id: int) -> BusinessService:
        """Logical delete: historical appointments keep their snapshots."""
        await self.access.require_business_owner(business_id, self.actor)
        service = await self.get(business_id, service_id)
        service.is_active = False
        service.deleted_at = utcnow()
        await self.session.flush()
        await self.audit.record(actor=self.actor, action="service.soft_delete", entity_type="service",
                                entity_id=service.id, business_id=business_id)
        return service

    async def reorder(self, business_id: int, ordered_ids: list[int]) -> None:
        await self.access.require_business_owner(business_id, self.actor)
        services = await self.biz.services(business_id)
        known = {s.id for s in services}
        if set(ordered_ids) != known:
            raise ValidationError("لیست ترتیب خدمات نامعتبر است.")
        by_id = {s.id: s for s in services}
        for idx, sid in enumerate(ordered_ids):
            by_id[sid].sort_order = idx
        await self.session.flush()

    async def create_category(self, business_id: int, name: str) -> BusinessServiceCategory:
        await self.access.require_business_owner(business_id, self.actor)
        name = name.strip()
        if not name or len(name) > 120:
            raise ValidationError("نام دسته‌بندی خدمت نامعتبر است.")
        existing = await self.biz.service_categories(business_id)
        if any(c.name == name for c in existing):
            raise ValidationError("این دسته‌بندی قبلاً وجود دارد.")
        cat = BusinessServiceCategory(business_id=business_id, name=name, sort_order=len(existing))
        self.session.add(cat)
        await self.session.flush()
        return cat

    async def delete_category(self, business_id: int, category_id: int) -> None:
        await self.access.require_business_owner(business_id, self.actor)
        cats = await self.biz.service_categories(business_id)
        cat = next((c for c in cats if c.id == category_id), None)
        if not cat:
            raise NotFoundError("دسته‌بندی یافت نشد.")
        cat.deleted_at = utcnow()
        for s in await self.biz.services(business_id):
            if s.category_id == category_id:
                s.category_id = None
        await self.session.flush()

    @staticmethod
    def display(service: BusinessService) -> str:
        price = format_price(service.price, service.price_display_mode)
        return (f"🛎 <b>{service.title}</b>\n⏱ {service.duration_minutes} دقیقه • {price}"
                + (f"\n📝 {service.description}" if service.description else ""))
