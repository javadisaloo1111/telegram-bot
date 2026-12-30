"""Global system settings management (super admin only)."""
from __future__ import annotations

from typing import Any

from app.database.models import BotSetting
from app.repositories import SystemRepository
from app.services.access import AccessService
from app.services.audit_service import AuditService
from app.services.exceptions import ValidationError

EDITABLE_BOOL_FIELDS = frozenset({
    "allow_new_businesses", "require_business_approval", "require_booking_approval",
    "maintenance_mode", "support_enabled", "reviews_enabled", "broadcast_enabled",
    "business_broadcast_enabled",
})
EDITABLE_INT_FIELDS = frozenset({
    "max_businesses_per_user", "max_active_bookings_per_customer",
})
EDITABLE_TEXT_FIELDS = frozenset({
    "system_name", "welcome_text", "rules_text", "privacy_text", "help_text",
    "welcome_photo_file_id",
})


class SettingsService:
    def __init__(self, session, actor=None) -> None:
        self.system = SystemRepository(session)
        self.access = AccessService(session, actor)
        self.audit = AuditService(session)

    async def get(self) -> BotSetting:
        return await self.system.settings()

    async def update(self, field: str, value: Any) -> BotSetting:
        await self.access.require_super_admin()
        setting = await self.system.settings()
        if field in EDITABLE_BOOL_FIELDS:
            if not isinstance(value, bool):
                raise ValidationError("مقدار باید بله یا خیر باشد.")
        elif field in EDITABLE_INT_FIELDS:
            if isinstance(value, bool) or not isinstance(value, int) or not (1 <= value <= 1000):
                raise ValidationError("عدد معتبر بین ۱ تا ۱۰۰۰ وارد کنید.")
        elif field in EDITABLE_TEXT_FIELDS:
            if value is not None and not isinstance(value, str):
                raise ValidationError("متن نامعتبر است.")
        else:
            raise ValidationError("این تنظیمات قابل ویرایش نیست.")
        setattr(setting, field, value)
        await self.audit.record(actor=self.access.user, action=f"settings.update.{field}",
                                entity_type="bot_settings", entity_id=1, details={"value": str(value)[:200]})
        return setting

    async def toggle_maintenance(self, *, value: bool | None = None) -> bool:
        await self.access.require_super_admin()
        setting = await self.system.settings()
        setting.maintenance_mode = (not setting.maintenance_mode) if value is None else value
        await self.audit.record(actor=self.access.user, action="settings.maintenance",
                                entity_type="bot_settings", entity_id=1,
                                details={"enabled": setting.maintenance_mode})
        return setting.maintenance_mode
