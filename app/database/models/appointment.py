"""Customer CRM, appointments, history, reminders, holds and waitlists."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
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
from app.database.models.enums import (
    AppointmentStatus,
    BookingSource,
    ChangeSource,
    HoldStatus,
    ReminderRecipient,
    ReminderStatus,
    WaitlistStatus,
)


class CustomerProfile(Base, IdMixin, TimestampMixin, SoftDeleteMixin):
    """Per-business customer record (strict tenant isolation by business_id)."""
    __tablename__ = "customer_profiles"
    __table_args__ = (
        UniqueConstraint("business_id", "phone", name="uq_customer_business_phone"),
        Index("ix_customer_business_user", "business_id", "user_id"),
    )

    business_id: Mapped[int] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    full_name: Mapped[str] = mapped_column(String(180), nullable=False)
    phone: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class CustomerFavoriteBusiness(Base, IdMixin):
    __tablename__ = "customer_favorite_businesses"
    __table_args__ = (UniqueConstraint("user_id", "business_id", name="uq_favorite_user_business"),)

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    business_id: Mapped[int] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)


class Appointment(Base, IdMixin, TimestampMixin):
    __tablename__ = "appointments"
    __table_args__ = (
        Index("ix_appointments_business_start_status", "business_id", "start_at", "status"),
        Index("ix_appointments_user_start", "user_id", "start_at"),
        Index("ix_appointments_business_phone", "business_id", "phone"),
        Index("ix_appointments_public_code", "public_code", unique=True),
    )

    business_id: Mapped[int] = mapped_column(
        ForeignKey("businesses.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    service_id: Mapped[int | None] = mapped_column(
        ForeignKey("business_services.id", ondelete="SET NULL"), nullable=True
    )
    customer_profile_id: Mapped[int | None] = mapped_column(
        ForeignKey("customer_profiles.id", ondelete="SET NULL"), nullable=True
    )
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    public_code: Mapped[str] = mapped_column(String(24), nullable=False)
    queue_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    service_title_snapshot: Mapped[str] = mapped_column(String(180), nullable=False)
    customer_name: Mapped[str] = mapped_column(String(180), nullable=False)
    phone: Mapped[str] = mapped_column(String(20), nullable=False)
    start_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, index=True)
    end_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    price_snapshot: Mapped[int | None] = mapped_column(Integer, nullable=True)
    price_display_snapshot: Mapped[str] = mapped_column(String(40), default="fixed", nullable=False)
    status: Mapped[AppointmentStatus] = mapped_column(
        str_enum(AppointmentStatus), default=AppointmentStatus.PENDING, nullable=False
    )
    source: Mapped[BookingSource] = mapped_column(
        str_enum(BookingSource), default=BookingSource.BOT, nullable=False
    )
    created_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    confirmed_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reschedule_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    customer_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    internal_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    status_history: Mapped[list[AppointmentStatusHistory]] = relationship(
        "AppointmentStatusHistory", back_populates="appointment", cascade="all, delete-orphan", lazy="select"
    )
    notes: Mapped[list[AppointmentNote]] = relationship(
        "AppointmentNote", back_populates="appointment", cascade="all, delete-orphan", lazy="select"
    )


class AppointmentStatusHistory(Base, IdMixin):
    __tablename__ = "appointment_status_history"

    appointment_id: Mapped[int] = mapped_column(
        ForeignKey("appointments.id", ondelete="CASCADE"), index=True, nullable=False
    )
    old_status: Mapped[AppointmentStatus | None] = mapped_column(str_enum(AppointmentStatus), nullable=True)
    new_status: Mapped[AppointmentStatus] = mapped_column(str_enum(AppointmentStatus), nullable=False)
    changed_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    source: Mapped[ChangeSource] = mapped_column(str_enum(ChangeSource), default=ChangeSource.SYSTEM, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)

    appointment: Mapped[Appointment] = relationship("Appointment", back_populates="status_history")


class AppointmentNote(Base, IdMixin, TimestampMixin):
    __tablename__ = "appointment_notes"

    appointment_id: Mapped[int] = mapped_column(
        ForeignKey("appointments.id", ondelete="CASCADE"), index=True, nullable=False
    )
    author_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    is_internal: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    appointment: Mapped[Appointment] = relationship("Appointment", back_populates="notes")


class AppointmentReminder(Base, IdMixin):
    __tablename__ = "appointment_reminders"
    __table_args__ = (
        UniqueConstraint("appointment_id", "recipient", "offset_minutes", name="uq_appt_reminder"),
        Index("ix_reminders_pending", "status", "scheduled_at"),
    )

    appointment_id: Mapped[int] = mapped_column(
        ForeignKey("appointments.id", ondelete="CASCADE"), index=True, nullable=False
    )
    recipient: Mapped[ReminderRecipient] = mapped_column(str_enum(ReminderRecipient), nullable=False)
    recipient_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    offset_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    scheduled_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, index=True)
    status: Mapped[ReminderStatus] = mapped_column(
        str_enum(ReminderStatus), default=ReminderStatus.PENDING, nullable=False
    )
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)


class AppointmentHold(Base, IdMixin, TimestampMixin):
    """Short-lived slot reservation used during checkout & waitlist offers."""
    __tablename__ = "appointment_holds"
    __table_args__ = (
        Index("ix_holds_active_window", "business_id", "start_at", "end_at", "status", "expires_at"),
    )

    business_id: Mapped[int] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    service_id: Mapped[int | None] = mapped_column(
        ForeignKey("business_services.id", ondelete="SET NULL"), nullable=True
    )
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    token: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    start_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    end_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    status: Mapped[HoldStatus] = mapped_column(str_enum(HoldStatus), default=HoldStatus.ACTIVE, nullable=False)
    appointment_id: Mapped[int | None] = mapped_column(
        ForeignKey("appointments.id", ondelete="SET NULL"), nullable=True
    )


class Waitlist(Base, IdMixin, TimestampMixin):
    __tablename__ = "waitlists"
    __table_args__ = (
        Index("ix_waitlist_lookup", "business_id", "service_id", "desired_date", "status", "created_at"),
    )

    business_id: Mapped[int] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    service_id: Mapped[int | None] = mapped_column(
        ForeignKey("business_services.id", ondelete="SET NULL"), nullable=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    customer_name: Mapped[str] = mapped_column(String(180), nullable=False)
    phone: Mapped[str] = mapped_column(String(20), nullable=False)
    desired_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[WaitlistStatus] = mapped_column(
        str_enum(WaitlistStatus), default=WaitlistStatus.WAITING, nullable=False
    )
    offered_hold_id: Mapped[int | None] = mapped_column(
        ForeignKey("appointment_holds.id", ondelete="SET NULL"), nullable=True
    )
    offered_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    offer_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
