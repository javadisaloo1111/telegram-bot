"""Multi-tenant business registration, moderation, profile, deep links & QR codes."""
from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from sqlalchemy import select

from app.config import get_settings
from app.database.base import utcnow
from app.database.models import (
    Business,
    BusinessCategory,
    BusinessImage,
    BusinessPublicLink,
    BusinessSetting,
    BusinessSocialLink,
    User,
)
from app.database.models.enums import BusinessImageKind, BusinessStatus, NotificationKind, UserRole
from app.repositories import BusinessRepository, SystemRepository, UserRepository
from app.services.access import AccessService
from app.services.audit_service import AuditService
from app.services.exceptions import NotFoundError, PolicyError, ValidationError
from app.utils.phone import normalize_mobile
from app.utils.qr import make_qr_png
from app.utils.security import secure_token

DEFAULT_CATEGORIES = [
    ("آرایشگاه و سالن زیبایی", "barbershop", "💇"),
    ("پزشک و مطب", "doctor", "🩺"),
    ("کلینیک و مرکز درمانی", "clinic", "🏥"),
    ("مشاور و روان‌شناس", "counseling", "🧠"),
    ("تعمیرگاه خودرو", "auto_repair", "🔧"),
    ("کارواش و دیتیلینگ", "car_wash", "🚗"),
    ("آموزشگاه و مدرس", "education", "🎓"),
    ("مرکز ورزشی", "fitness", "🏋️"),
    ("سالن ماساژ", "massage", "💆"),
    ("عکاسی و آتلیه", "photography", "📷"),
    ("مراکز خدماتی", "services", "🛠️"),
    ("سایر", "other", "🏢"),
]


class BusinessService:
    def __init__(self, session, actor: User | None = None) -> None:
        self.session = session
        self.actor = actor
        self.biz = BusinessRepository(session)
        self.users = UserRepository(session)
        self.system = SystemRepository(session)
        self.access = AccessService(session, actor)
        self.audit = AuditService(session)

    async def seed_categories(self) -> int:
        created = 0
        existing = {c.slug for c in await self.biz.categories()}
        for idx, (name, slug, icon) in enumerate(DEFAULT_CATEGORIES):
            if slug not in existing:
                self.session.add(BusinessCategory(name_fa=name, slug=slug, icon=icon, sort_order=idx))
                created += 1
        if created:
            await self.session.flush()
        setting = await self.system.settings()
        setting.default_categories_seeded = True
        return created

    async def categories(self, *, active_only: bool = True) -> list[BusinessCategory]:
        return await self.biz.categories(active_only=active_only)

    async def create_category(self, name_fa: str, icon: str = "🏢") -> BusinessCategory:
        await self.access.require_super_admin()
        name_fa = name_fa.strip()
        if not name_fa or len(name_fa) > 120:
            raise ValidationError("نام صنف معتبر نیست.")
        if any(c.name_fa == name_fa for c in await self.biz.categories()):
            raise ValidationError("این صنف قبلاً ثبت شده است.")
        cat = BusinessCategory(name_fa=name_fa, slug=secure_token(10).lower(), icon=icon[:16])
        self.session.add(cat)
        await self.session.flush()
        await self.audit.record(actor=self.actor, action="category.create", entity_type="category",
                                entity_id=cat.id, details={"name": name_fa})
        return cat

    async def set_category_active(self, category_id: int, active: bool) -> BusinessCategory:
        await self.access.require_super_admin()
        cat = await self.biz.category(category_id)
        if not cat:
            raise NotFoundError("صنف یافت نشد.")
        cat.is_active = active
        await self.session.flush()
        await self.audit.record(actor=self.actor, action="category.toggle", entity_type="category",
                                entity_id=category_id, details={"active": active})
        return cat

    async def delete_category(self, category_id: int) -> None:
        await self.access.require_super_admin()
        cat = await self.biz.category(category_id)
        if not cat:
            raise NotFoundError("صنف یافت نشد.")
        cat.deleted_at = utcnow()
        cat.is_active = False
        await self.session.flush()
        await self.audit.record(actor=self.actor, action="category.delete", entity_type="category",
                                entity_id=category_id)

    async def complete_registration(self, actor: User, data: dict[str, Any]) -> Business:
        """Create a business from validated wizard data, plus owner link and settings."""
        settings = await self.system.settings()
        if not settings.allow_new_businesses:
            raise PolicyError("ثبت کسب‌وکار جدید در حال حاضر غیرفعال است.")
        existing = await self.biz.by_owner(actor.id)
        if len(existing) >= settings.max_businesses_per_user:
            raise PolicyError(f"حداکثر {settings.max_businesses_per_user} کسب‌وکار می‌توانید ثبت کنید.")
        name = (data.get("name") or "").strip()
        owner_name = (data.get("owner_name") or "").strip() or actor.full_name
        phone = normalize_mobile(data.get("phone") or "")
        if not name or len(name) > 180:
            raise ValidationError("نام تجاری کسب‌وکار را وارد کنید.")
        if not phone:
            raise ValidationError("شماره تماس معتبر نیست.")
        category_id = data.get("category_id")
        category_other = None
        if category_id == -1 or category_id is None:
            category_id = None
            category_other = (data.get("category_custom_name") or "سایر").strip()[:120]
        elif await self.biz.category(category_id) is None:
            raise ValidationError("صنف انتخاب‌شده معتبر نیست.")
        status = BusinessStatus.PENDING if settings.require_business_approval else BusinessStatus.ACTIVE
        business = Business(
            public_id=secure_token(14),
            owner_user_id=actor.id,
            category_id=category_id,
            category_custom_name=category_other,
            name=name,
            owner_name=owner_name,
            description=data.get("description"),
            phone=phone,
            city=data.get("city"),
            address=data.get("address"),
            latitude=data.get("latitude"),
            longitude=data.get("longitude"),
            owner_photo_file_id=data.get("owner_photo_file_id"),
            cover_photo_file_id=data.get("cover_photo_file_id"),
            instagram=data.get("instagram"),
            website=data.get("website"),
            booking_rules=data.get("booking_rules"),
            status=status,
        )
        self.session.add(business)
        await self.session.flush()
        self.session.add(BusinessSetting(business_id=business.id,
                                         reminder_offsets_minutes=settings.default_reminder_offsets))
        await self.biz.ensure_owner_link(business)
        await self.ensure_public_link(business)
        await self.users.grant_role(actor.id, UserRole.BUSINESS_OWNER)

        for file_id in data.get("gallery_file_ids") or []:
            self.session.add(BusinessImage(
                business_id=business.id, file_id=file_id, kind=BusinessImageKind.GALLERY
            ))
        for platform, url in (data.get("social_links") or {}).items():
            self._validate_url(url)
            self.session.add(BusinessSocialLink(business_id=business.id, platform=platform, url=url))
        await self.session.flush()

        await self.audit.record(actor=actor, action="business.register", entity_type="business",
                                entity_id=business.id, details={"name": name, "status": status.value})
        # Notify every super admin about a newly registered business.
        for admin in await self.users.admins():
            await self.system.enqueue_notification(
                user_id=admin.id, business_id=business.id, kind=NotificationKind.NEW_BUSINESS,
                text=f"🏢 کسب‌وکار جدید در انتظار بررسی: {name} (#{business.id}) توسط {owner_name}",
            )
        return business

    @staticmethod
    def _validate_url(url: str) -> None:
        parsed = urlparse(url.strip())
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValidationError("لینک باید با http:// یا https:// شروع شود.")

    async def set_status(self, business_id: int, status: BusinessStatus, *,
                         reason: str | None = None) -> Business:
        await self.access.require_super_admin()
        business = await self.biz.get(business_id)
        if not business:
            raise NotFoundError("کسب‌وکار یافت نشد.")
        business.status = status
        business.approval_note = reason
        await self.session.flush()
        owner = await self.users.by_id(business.owner_user_id)
        text = None
        if owner:
            if status == BusinessStatus.ACTIVE:
                text = f"✅ کسب‌وکار «{business.name}» تأیید شد و اکنون فعال است."
            elif status == BusinessStatus.REJECTED:
                text = f"❌ کسب‌وکار «{business.name}» رد شد. دلیل: {reason or 'مشخص نشده'}"
            elif status == BusinessStatus.BLOCKED:
                text = f"⛔ کسب‌وکار «{business.name}» مسدود شد."
            if text:
                await self.system.enqueue_notification(
                    user_id=owner.id, business_id=business.id,
                    kind=NotificationKind.BUSINESS_APPROVED if status == BusinessStatus.ACTIVE
                    else NotificationKind.BUSINESS_REJECTED,
                    text=text,
                )
        await self.audit.record(actor=self.actor, action=f"business.status.{status.value}",
                                entity_type="business", entity_id=business_id,
                                details={"reason": reason})
        return business

    async def soft_delete(self, business_id: int) -> Business:
        await self.access.require_super_admin()
        business = await self.biz.get(business_id)
        if not business:
            raise NotFoundError("کسب‌وکار یافت نشد.")
        business.deleted_at = utcnow()
        business.status = BusinessStatus.INACTIVE
        for link in await self.biz.links(business_id):
            link.is_active = False
            link.deactivated_at = utcnow()
        await self.session.flush()
        await self.audit.record(actor=self.actor, action="business.soft_delete",
                                entity_type="business", entity_id=business_id)
        return business

    async def update_profile(self, business_id: int, fields: dict[str, Any]) -> Business:
        await self.access.require_business_owner(business_id, self.actor)
        business = await self.biz.get(business_id)
        if not business:
            raise NotFoundError("کسب‌وکار یافت نشد.")
        allowed = {
            "name", "owner_name", "description", "phone", "city", "address",
            "latitude", "longitude", "owner_photo_file_id", "cover_photo_file_id",
            "instagram", "website", "booking_rules",
        }
        for key, value in fields.items():
            if key not in allowed:
                continue
            if key == "phone":
                value = normalize_mobile(str(value))
                if not value:
                    raise ValidationError("شماره تماس معتبر نیست.")
            if key == "website" and value:
                self._validate_url(str(value))
            if key == "name" and (not value or len(str(value)) > 180):
                raise ValidationError("نام کسب‌وکار نامعتبر است.")
            setattr(business, key, value)
        business.last_activity_at = utcnow()
        await self.session.flush()
        await self.audit.record(actor=self.actor, action="business.update", entity_type="business",
                                entity_id=business_id, details={"fields": sorted(fields.keys())})
        return business

    async def add_image(self, business_id: int, file_id: str, *,
                        kind: BusinessImageKind = BusinessImageKind.GALLERY,
                        caption: str | None = None) -> BusinessImage:
        await self.access.require_business_owner(business_id, self.actor)
        img = BusinessImage(business_id=business_id, file_id=file_id, kind=kind, caption=caption)
        self.session.add(img)
        await self.session.flush()
        return img

    async def remove_image(self, business_id: int, image_id: int) -> None:
        await self.access.require_business_owner(business_id, self.actor)
        img = await self.session.scalar(
            select(BusinessImage).where(
                BusinessImage.id == image_id, BusinessImage.business_id == business_id
            )
        )
        if not img:
            raise NotFoundError("تصویر یافت نشد.")
        img.deleted_at = utcnow()
        await self.session.flush()

    @staticmethod
    def deep_link(token: str, *, bot_username: str | None = None) -> str:
        username = (bot_username or get_settings().bot_username).strip().lstrip("@")
        if not username:
            raise ValidationError("نام کاربری ربات (BOT_USERNAME) تنظیم نشده است.")
        payload = f"b_{token}"
        if len(payload) > 64:
            raise ValidationError("پارامتر لینک از محدودیت ۶۴ کاراکتر تلگرام عبور کرد.")
        return f"https://t.me/{username}?start={payload}"

    async def ensure_public_link(self, business: Business) -> BusinessPublicLink:
        link = await self.biz.active_link(business.id)
        if link:
            return link
        token = secure_token(12)
        link = BusinessPublicLink(business_id=business.id, token=token, is_active=True)
        self.session.add(link)
        await self.session.flush()
        return link

    async def regenerate_link(self, business_id: int, *, deactivate_old: bool = False) -> BusinessPublicLink:
        await self.access.require_business_owner(business_id, self.actor)
        if deactivate_old:
            for old in await self.biz.links(business_id):
                old.is_active = False
                old.deactivated_at = utcnow()
        token = secure_token(12)
        link = BusinessPublicLink(business_id=business_id, token=token, is_active=True)
        self.session.add(link)
        await self.session.flush()
        await self.audit.record(actor=self.actor, action="business.link.regenerate",
                                entity_type="business", entity_id=business_id,
                                details={"deactivate_old": deactivate_old})
        return link

    async def qr_png(self, business: Business, *, link: BusinessPublicLink | None = None) -> bytes:
        link = link or await self.ensure_public_link(business)
        return make_qr_png(self.deep_link(link.token))

    async def track_visit(self, token: str, telegram_id: int, user_id: int | None) -> Business | None:
        """Resolve a deep-link token, log the visit (distinguishing unique visitors)."""
        link = await self.biz.by_token(token)
        if link is None or link.business.deleted_at is not None:
            return None
        await self.biz.record_visit(link, telegram_id, user_id)
        link.business.last_activity_at = utcnow()
        await self.session.flush()
        return link.business

    async def profile_summary(self, business_id: int) -> dict[str, Any]:
        from sqlalchemy import func, select

        from app.database.models import Appointment, CustomerProfile
        from app.repositories import ReviewRepository
        reviews = ReviewRepository(self.session)
        rating, review_count = await reviews.rating_summary(business_id)
        customers = int(await self.session.scalar(
            select(func.count(CustomerProfile.id)).where(
                CustomerProfile.business_id == business_id, CustomerProfile.deleted_at.is_(None)
            )
        )) or 0
        services = len(await self.biz.services(business_id))
        appointments = int(await self.session.scalar(
            select(func.count(Appointment.id)).where(Appointment.business_id == business_id)
        )) or 0
        link_stats = await self.biz.link_stats(business_id)
        return {
            "customers": customers, "services": services, "appointments": appointments,
            "rating": rating, "reviews": review_count, **link_stats,
        }
