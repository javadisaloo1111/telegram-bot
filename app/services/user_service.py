"""User lifecycle, profiles, notification preferences and admin grants."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select

from app.config import get_settings
from app.database.base import utcnow
from app.database.models import Appointment, Business, User
from app.database.models.enums import AdminPermission, UserRole
from app.repositories import (
    AppointmentRepository,
    BusinessRepository,
    SystemRepository,
    UserRepository,
)
from app.services.access import AccessService
from app.services.audit_service import AuditService
from app.services.exceptions import NotFoundError, ValidationError
from app.utils.persian import jalali_date
from app.utils.phone import normalize_mobile


class UserService:
    def __init__(self, session, actor: User | None = None) -> None:
        self.session = session
        self.actor = actor
        self.users = UserRepository(session)
        self.businesses = BusinessRepository(session)
        self.appointments = AppointmentRepository(session)
        self.system = SystemRepository(session)
        self.access = AccessService(session, actor)
        self.audit = AuditService(session)

    async def register_from_telegram(self, telegram_id: int, *, username: str | None = None,
                                     first_name: str | None = None, last_name: str | None = None,
                                     language_code: str = "fa") -> tuple[User, bool]:
        user, created = await self.users.get_or_create(
            telegram_id, username=username, first_name=first_name,
            last_name=last_name, language_code=language_code,
        )
        if await self.access.is_super_admin(user) and UserRole.SUPER_ADMIN not in user.role_set:
            await self.users.grant_role(user.id, UserRole.SUPER_ADMIN)
            user = await self.users.by_telegram_id(telegram_id)
        if created:
            await self.audit.record(actor=user, action="user.register", entity_type="user",
                                    entity_id=user.id)
        else:
            user.last_activity_at = utcnow()
        return user, created

    async def touch(self, user: User) -> None:
        user.last_activity_at = utcnow()
        await self.session.flush()

    async def set_phone(self, user: User, raw_phone: str) -> User:
        phone = normalize_mobile(raw_phone)
        if not phone:
            raise ValidationError("شماره موبایل معتبر نیست. مثال: 09123456789")
        user.phone = phone
        await self.session.flush()
        await self.audit.record(actor=user, action="user.set_phone", entity_type="user", entity_id=user.id)
        return user

    async def set_name(self, user: User, first_name: str, last_name: str = "") -> User:
        first_name = first_name.strip()
        last_name = last_name.strip()
        if not first_name or len(first_name) > 128 or len(last_name) > 128:
            raise ValidationError("نام وارد شده نامعتبر است.")
        user.first_name = first_name
        user.last_name = last_name or None
        await self.session.flush()
        return user

    async def toggle_notifications(self, user: User) -> bool:
        user.notification_enabled = not user.notification_enabled
        await self.session.flush()
        return user.notification_enabled

    async def toggle_marketing(self, user: User) -> bool:
        user.marketing_consent = not user.marketing_consent
        await self.session.flush()
        return user.marketing_consent

    async def set_blocked(self, telegram_id: int, blocked: bool, reason: str | None = None) -> User:
        await self.access.require_super_admin()
        user = await self.users.by_telegram_id(telegram_id)
        if not user:
            raise NotFoundError("کاربر یافت نشد.")
        user.is_active = not blocked
        await self.session.flush()
        await self.audit.record(actor=self.actor, action="user.block" if blocked else "user.unblock",
                                entity_type="user", entity_id=user.id, details={"reason": reason})
        return user

    async def set_bot_blocked(self, telegram_id: int, blocked: bool) -> None:
        user = await self.users.by_telegram_id(telegram_id)
        if user and user.is_bot_blocked != blocked:
            user.is_bot_blocked = blocked
            await self.session.flush()

    async def grant_admin(self, telegram_id: int, *, note: str | None = None,
                          permissions: list[AdminPermission] | None = None) -> User:
        await self.access.require_super_admin()
        if telegram_id in get_settings().admin_ids:
            raise ValidationError("این کاربر از قبل مدیرکل اصلی است.")
        user = await self.users.by_telegram_id(telegram_id)
        if not user:
            raise NotFoundError("کاربر با این شناسه تلگرام یافت نشد؛ ابتدا باید ربات را-start کرده باشد.")
        await self.users.add_admin(user, note=note, created_by=self.actor.id if self.actor else None,
                                   permissions=permissions)
        await self.audit.record(actor=self.actor, action="admin.grant", entity_type="user",
                                entity_id=user.id, details={"telegram_id": telegram_id})
        return user

    async def revoke_admin(self, telegram_id: int) -> bool:
        await self.access.require_super_admin()
        if telegram_id in get_settings().admin_ids:
            raise ValidationError("مدیرکل اصلی تعریف‌شده در .env قابل حذف از طریق ربات نیست.")
        ok = await self.users.remove_admin(telegram_id)
        if ok:
            await self.audit.record(actor=self.actor, action="admin.revoke", entity_type="user",
                                    entity_id=telegram_id)
        return ok

    async def unified_customers(self, *, limit: int = 50, offset: int = 0) -> list[dict]:
        """All customers across all businesses with their booking details."""
        await self.access.require_super_admin()
        stmt = select(Appointment).order_by(Appointment.created_at.desc()).limit(limit).offset(offset)
        rows = (await self.session.execute(stmt)).scalars()
        return [{"appointment_id": a.id, "business_id": a.business_id, "customer": a.customer_name,
                 "phone": a.phone, "service": a.service_title_snapshot,
                 "date": jalali_date(a.start_at.date()), "status": a.status.value,
                 "code": a.public_code} for a in rows]

    async def stats_today(self) -> dict[str, int]:
        now = utcnow()
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        new_users = int(await self.session.scalar(
            select(func.count(User.id)).where(User.created_at >= start)
        )) or 0
        new_biz = int(await self.session.scalar(
            select(func.count(Business.id)).where(Business.created_at >= start)
        )) or 0
        appts_today = await self.appointments.count_in_range(start, start + timedelta(days=1))
        return {"new_users": new_users, "new_businesses": new_biz, "appointments_today": appts_today}
