"""Central authorization: numeric Telegram ID super admins + strict tenant isolation."""
from __future__ import annotations

from app.config import get_settings
from app.database.models import Appointment, User
from app.database.models.enums import AdminPermission
from app.repositories import AppointmentRepository, BusinessRepository, UserRepository
from app.services.exceptions import AccessDeniedError


class AccessService:
    def __init__(self, session, user: User | None = None) -> None:
        self.session = session
        self.user = user
        self.users = UserRepository(session)
        self.businesses = BusinessRepository(session)
        self.appointments = AppointmentRepository(session)

    async def _telegram_id(self, user_or_id: User | int | None) -> int | None:
        if user_or_id is None:
            return self.user.telegram_id if self.user else None
        if isinstance(user_or_id, int):
            return user_or_id
        return user_or_id.telegram_id

    async def is_super_admin(self, user_or_id: User | int | None = None) -> bool:
        """Super admin identity is ALWAYS a numeric Telegram user ID from env or admin_users."""
        telegram_id = await self._telegram_id(user_or_id)
        if telegram_id is None:
            return False
        if telegram_id in get_settings().admin_ids:
            return True
        record = await self.users.get_admin_record(telegram_id)
        return bool(record and record.is_active)

    async def require_super_admin(self, user_or_id: User | int | None = None) -> User:
        if not await self.is_super_admin(user_or_id):
            raise AccessDeniedError("دسترسی پنل مدیریت کل سامانه فقط برای مدیران مجاز است.")
        tid = await self._telegram_id(user_or_id)
        user = await self.users.by_telegram_id(tid)
        if user is None:
            raise AccessDeniedError()
        return user

    async def has_permission(self, permission: AdminPermission,
                             user_or_id: User | int | None = None) -> bool:
        if not await self.is_super_admin(user_or_id):
            return False
        tid = await self._telegram_id(user_or_id)
        record = await self.users.get_admin_record(tid)
        if record is None:
            return True  # env-configured root super admin has all permissions
        return any(p.permission in (AdminPermission.ALL, permission) for p in record.permissions)

    async def require_permission(self, permission: AdminPermission,
                                 user_or_id: User | int | None = None) -> None:
        if not await self.has_permission(permission, user_or_id):
            raise AccessDeniedError("مجوز لازم برای این عملیات را ندارید.")

    async def is_business_owner(self, business_id: int, user_or_id: User | int | None = None) -> bool:
        user = await self._resolve_user(user_or_id)
        if user is None:
            return False
        if await self.is_super_admin(user):
            return True
        return await self.businesses.owned_by_user(user.id, business_id) is not None

    async def require_business_owner(self, business_id: int,
                                     user_or_id: User | int | None = None) -> User:
        user = await self._resolve_user(user_or_id)
        if user is None or not await self.is_business_owner(business_id, user):
            raise AccessDeniedError("شما مالک این کسب‌وکار نیستید.")
        return user

    async def require_appointment_access(self, appointment_id: int,
                                         user_or_id: User | int | None = None) -> Appointment:
        user = await self._resolve_user(user_or_id)
        appt = await self.appointments.get(appointment_id)
        if appt is None or user is None:
            raise AccessDeniedError("به این رزرو دسترسی ندارید.")
        if appt.user_id == user.id or await self.is_business_owner(appt.business_id, user):
            return appt
        raise AccessDeniedError("به این رزرو دسترسی ندارید.")

    async def _resolve_user(self, user_or_id: User | int | None) -> User | None:
        if user_or_id is None:
            return self.user
        if isinstance(user_or_id, int):
            return await self.users.by_telegram_id(user_or_id)
        return user_or_id
