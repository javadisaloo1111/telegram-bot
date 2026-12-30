"""Tenant (business) profile, catalog, schedule, settings and public deep links."""
from __future__ import annotations

from datetime import date, datetime, time
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.database.base import (
    IdMixin,
    SoftDeleteMixin,
    TimestampMixin,
    UTCDateTime,
    str_enum,
    utcnow,
)
from app.database.models.enums import BusinessImageKind, BusinessStatus


class BusinessCategory(Base, IdMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "business_categories"

    name_fa: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True, nullable=False)
    icon: Mapped[str] = mapped_column(String(16), default="🏢", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class Business(Base, IdMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "businesses"
    __table_args__ = (
        Index("ix_businesses_status_city", "status", "city"),
        Index("ix_businesses_owner_status", "owner_user_id", "status"),
    )

    public_id: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    owner_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("business_categories.id", ondelete="SET NULL"), nullable=True
    )
    category_custom_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    name: Mapped[str] = mapped_column(String(180), nullable=False, index=True)
    owner_name: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    phone: Mapped[str] = mapped_column(String(20), nullable=False)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    owner_photo_file_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    cover_photo_file_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    instagram: Mapped[str | None] = mapped_column(String(120), nullable=True)
    website: Mapped[str | None] = mapped_column(String(255), nullable=True)
    booking_rules: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[BusinessStatus] = mapped_column(
        str_enum(BusinessStatus), default=BusinessStatus.DRAFT, nullable=False, index=True
    )
    approval_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    admin_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_activity_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)

    category: Mapped[BusinessCategory | None] = relationship("BusinessCategory", lazy="selectin")
    settings: Mapped[BusinessSetting] = relationship(
        "BusinessSetting", back_populates="business", uselist=False, cascade="all, delete-orphan", lazy="selectin"
    )
    images: Mapped[list[BusinessImage]] = relationship(
        "BusinessImage", back_populates="business", cascade="all, delete-orphan", lazy="select"
    )
    social_links: Mapped[list[BusinessSocialLink]] = relationship(
        "BusinessSocialLink", back_populates="business", cascade="all, delete-orphan", lazy="selectin"
    )
    services: Mapped[list[BusinessService]] = relationship(
        "BusinessService", back_populates="business", cascade="all, delete-orphan", lazy="select"
    )
    public_links: Mapped[list[BusinessPublicLink]] = relationship(
        "BusinessPublicLink", back_populates="business", cascade="all, delete-orphan", lazy="select"
    )

    @property
    def category_label(self) -> str:
        return self.category.name_fa if self.category else (self.category_custom_name or "سایر")


class BusinessOwner(Base, IdMixin, TimestampMixin):
    """M2M allowing multiple staff/owners per business in the future."""
    __tablename__ = "business_owners"
    __table_args__ = (UniqueConstraint("business_id", "user_id", name="uq_business_owner"),)

    business_id: Mapped[int] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    role_title: Mapped[str] = mapped_column(String(80), default="مالک", nullable=False)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    can_manage: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class BusinessImage(Base, IdMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "business_images"

    business_id: Mapped[int] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    file_id: Mapped[str] = mapped_column(String(255), nullable=False)
    kind: Mapped[BusinessImageKind] = mapped_column(
        str_enum(BusinessImageKind), default=BusinessImageKind.GALLERY, nullable=False
    )
    caption: Mapped[str | None] = mapped_column(String(255), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    business: Mapped[Business] = relationship("Business", back_populates="images")


class BusinessSocialLink(Base, IdMixin, TimestampMixin):
    __tablename__ = "business_social_links"
    __table_args__ = (UniqueConstraint("business_id", "platform", name="uq_business_social"),)

    business_id: Mapped[int] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    platform: Mapped[str] = mapped_column(String(40), nullable=False)
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    business: Mapped[Business] = relationship("Business", back_populates="social_links")


class BusinessSetting(Base, IdMixin, TimestampMixin):
    __tablename__ = "business_settings"

    business_id: Mapped[int] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Tehran", nullable=False)
    allow_online_booking: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    auto_approve_bookings: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    allow_cancellation: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    cancel_min_hours: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    allow_reschedule: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    reschedule_min_hours: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    max_reschedules: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    reschedule_requires_approval: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    min_lead_minutes: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    max_advance_days: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    same_day_booking_allowed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    max_active_bookings_per_customer: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    buffer_between_services_minutes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    slot_hold_minutes: Mapped[int] = mapped_column(Integer, default=7, nullable=False)
    require_phone: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    reviews_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    review_moderation_required: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    review_edit_minutes: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    broadcast_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reminder_offsets_minutes: Mapped[list[int]] = mapped_column(
        JSON, default=lambda: [1440, 120, 30], nullable=False
    )
    daily_digest_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    daily_digest_time: Mapped[str] = mapped_column(String(5), default="08:00", nullable=False)
    waitlist_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    waitlist_offer_minutes: Mapped[int] = mapped_column(Integer, default=10, nullable=False)

    business: Mapped[Business] = relationship("Business", back_populates="settings")


class BusinessServiceCategory(Base, IdMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "business_service_categories"
    __table_args__ = (UniqueConstraint("business_id", "name", name="uq_service_category"),)

    business_id: Mapped[int] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class BusinessService(Base, IdMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "business_services"
    __table_args__ = (Index("ix_services_business_active_order", "business_id", "is_active", "sort_order"),)

    business_id: Mapped[int] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("business_service_categories.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_minutes: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    price: Mapped[int | None] = mapped_column(Integer, nullable=True)  # toman
    price_display_mode: Mapped[str] = mapped_column(
        String(20), default="fixed", nullable=False
    )  # fixed | call | negotiable
    photo_file_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    buffer_after_minutes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    online_booking: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    business: Mapped[Business] = relationship("Business", back_populates="services")
    category: Mapped[BusinessServiceCategory | None] = relationship("BusinessServiceCategory", lazy="selectin")


class BusinessWorkingHour(Base, IdMixin, TimestampMixin):
    """Weekday template. weekday: 0=Saturday ... 6=Friday (Iranian week)."""
    __tablename__ = "business_working_hours"
    __table_args__ = (UniqueConstraint("business_id", "weekday", name="uq_business_weekday"),)

    business_id: Mapped[int] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    weekday: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    slot_interval_minutes: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    break_start: Mapped[time | None] = mapped_column(Time, nullable=True)
    break_end: Mapped[time | None] = mapped_column(Time, nullable=True)
    default_start: Mapped[time | None] = mapped_column(Time, nullable=True)
    default_end: Mapped[time | None] = mapped_column(Time, nullable=True)
    capacity: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    intervals: Mapped[list[BusinessWorkingInterval]] = relationship(
        "BusinessWorkingInterval",
        back_populates="working_hour",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="BusinessWorkingInterval.sort_order",
    )


class BusinessWorkingInterval(Base, IdMixin):
    __tablename__ = "business_working_intervals"

    business_id: Mapped[int] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    working_hour_id: Mapped[int] = mapped_column(
        ForeignKey("business_working_hours.id", ondelete="CASCADE"), index=True, nullable=False
    )
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    working_hour: Mapped[BusinessWorkingHour] = relationship("BusinessWorkingHour", back_populates="intervals")


class BusinessHoliday(Base, IdMixin, TimestampMixin):
    __tablename__ = "business_holidays"
    __table_args__ = (UniqueConstraint("business_id", "date", name="uq_business_holiday_date"),)

    business_id: Mapped[int] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)


class BusinessScheduleOverride(Base, IdMixin, TimestampMixin):
    """Per-date override: open/closed, custom intervals or online-booking block."""
    __tablename__ = "business_schedule_overrides"
    __table_args__ = (UniqueConstraint("business_id", "date", name="uq_business_schedule_override_date"),)

    business_id: Mapped[int] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    is_open: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    intervals: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    block_online_booking: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)


class BusinessPublicLink(Base, IdMixin, TimestampMixin):
    __tablename__ = "business_public_links"

    business_id: Mapped[int] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    token: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    deactivated_at: Mapped[datetime | None] = mapped_column(nullable=True)

    business: Mapped[Business] = relationship("Business", back_populates="public_links")


class BusinessLinkVisit(Base, IdMixin, TimestampMixin):
    __tablename__ = "business_link_visits"
    __table_args__ = (
        Index("ix_link_visits_business_user", "business_id", "telegram_id"),
        Index("ix_link_visits_business_unique", "business_id", "is_unique_visitor"),
    )

    link_id: Mapped[int] = mapped_column(
        ForeignKey("business_public_links.id", ondelete="CASCADE"), index=True, nullable=False
    )
    business_id: Mapped[int] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    telegram_id: Mapped[int] = mapped_column(BigInteger, index=True, nullable=False)
    visited_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)
    is_unique_visitor: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    source: Mapped[str] = mapped_column(String(20), default="deep_link", nullable=False)
