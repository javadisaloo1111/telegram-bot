"""Global settings, notifications, broadcasts, audit and system logs."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.database.base import IdMixin, TimestampMixin, UTCDateTime, str_enum, utcnow
from app.database.models.enums import (
    BroadcastAudience,
    CampaignStatus,
    DeliveryStatus,
    NotificationKind,
    RecipientStatus,
)


class BotSetting(Base, TimestampMixin):
    __tablename__ = "bot_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    system_name: Mapped[str] = mapped_column(String(120), default="نوبت‌دهی هوشمند", nullable=False)
    welcome_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    welcome_photo_file_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    allow_new_businesses: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    require_business_approval: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    require_booking_approval: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    rules_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    privacy_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    help_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    auto_message_templates: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    default_reminder_offsets: Mapped[list[int]] = mapped_column(
        JSON, default=lambda: [1440, 120, 30], nullable=False
    )
    max_businesses_per_user: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    max_active_bookings_per_customer: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    maintenance_mode: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    support_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    reviews_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    broadcast_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    business_broadcast_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    default_categories_seeded: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class Notification(Base, IdMixin):
    __tablename__ = "notifications"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    business_id: Mapped[int | None] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), nullable=True
    )
    appointment_id: Mapped[int | None] = mapped_column(
        ForeignKey("appointments.id", ondelete="CASCADE"), nullable=True
    )
    kind: Mapped[NotificationKind] = mapped_column(str_enum(NotificationKind), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[DeliveryStatus] = mapped_column(
        str_enum(DeliveryStatus), default=DeliveryStatus.PENDING, nullable=False, index=True
    )
    scheduled_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)


class BroadcastCampaign(Base, IdMixin, TimestampMixin):
    __tablename__ = "broadcast_campaigns"

    created_by_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    business_id: Mapped[int | None] = mapped_column(
        ForeignKey("businesses.id", ondelete="SET NULL"), nullable=True
    )
    audience: Mapped[BroadcastAudience] = mapped_column(str_enum(BroadcastAudience), nullable=False)
    filter_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    photo_file_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    video_file_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    document_file_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    caption: Mapped[str | None] = mapped_column(Text, nullable=True)
    inline_keyboard_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    status: Mapped[CampaignStatus] = mapped_column(
        str_enum(CampaignStatus), default=CampaignStatus.DRAFT, nullable=False, index=True
    )
    total_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    success_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    blocked_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class BroadcastRecipient(Base, IdMixin):
    __tablename__ = "broadcast_recipients"

    campaign_id: Mapped[int] = mapped_column(
        ForeignKey("broadcast_campaigns.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[RecipientStatus] = mapped_column(
        str_enum(RecipientStatus), default=RecipientStatus.PENDING, nullable=False, index=True
    )
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)
    __table_args__ = (UniqueConstraint("campaign_id", "user_id"),)


class AuditLog(Base, IdMixin):
    __tablename__ = "audit_logs"

    actor_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    actor_telegram_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    action: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(60), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    business_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    details_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False, index=True)


class SystemLog(Base, IdMixin):
    __tablename__ = "system_logs"

    level: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    module: Mapped[str] = mapped_column(String(120), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    request_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(40), default="open", nullable=False)
    exception_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False, index=True)
