"""Domain enumerations used across models and services."""
from __future__ import annotations

import enum


class UserRole(enum.StrEnum):
    SUPER_ADMIN = "super_admin"
    BUSINESS_OWNER = "business_owner"
    CUSTOMER = "customer"


class AdminPermission(enum.StrEnum):
    ALL = "all"
    MANAGE_BUSINESSES = "manage_businesses"
    MANAGE_USERS = "manage_users"
    MANAGE_BOOKINGS = "manage_bookings"
    MANAGE_SETTINGS = "manage_settings"
    MANAGE_BROADCAST = "manage_broadcast"
    MANAGE_SUPPORT = "manage_support"
    VIEW_LOGS = "view_logs"


class BusinessStatus(enum.StrEnum):
    DRAFT = "draft"
    PENDING = "pending"
    ACTIVE = "active"
    INACTIVE = "inactive"
    BLOCKED = "blocked"
    REJECTED = "rejected"


class BusinessImageKind(enum.StrEnum):
    LOGO = "logo"
    COVER = "cover"
    GALLERY = "gallery"


class AppointmentStatus(enum.StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"
    CANCELLED_CUSTOMER = "cancelled_customer"
    CANCELLED_BUSINESS = "cancelled_business"
    COMPLETED = "completed"
    NO_SHOW = "no_show"
    EXPIRED = "expired"


BLOCKING_APPOINTMENT_STATUSES = frozenset(
    {AppointmentStatus.PENDING, AppointmentStatus.CONFIRMED}
)
CANCELLED_APPOINTMENT_STATUSES = frozenset(
    {AppointmentStatus.CANCELLED_CUSTOMER, AppointmentStatus.CANCELLED_BUSINESS, AppointmentStatus.REJECTED}
)


class BookingSource(enum.StrEnum):
    BOT = "bot"
    DEEP_LINK = "deep_link"
    MANUAL = "manual"
    WAITLIST = "waitlist"


class ChangeSource(enum.StrEnum):
    CUSTOMER = "customer"
    BUSINESS = "business"
    SUPER_ADMIN = "super_admin"
    SYSTEM = "system"


class HoldStatus(enum.StrEnum):
    ACTIVE = "active"
    RELEASED = "released"
    CONVERTED = "converted"
    EXPIRED = "expired"


class WaitlistStatus(enum.StrEnum):
    WAITING = "waiting"
    OFFERED = "offered"
    BOOKED = "booked"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class ReminderRecipient(enum.StrEnum):
    CUSTOMER = "customer"
    OWNER = "owner"


class ReminderStatus(enum.StrEnum):
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    SKIPPED = "skipped"


class ReviewStatus(enum.StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class ReportStatus(enum.StrEnum):
    OPEN = "open"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"


class TicketCategory(enum.StrEnum):
    BOOKING_ISSUE = "booking_issue"
    BUSINESS_ISSUE = "business_issue"
    QR_ISSUE = "qr_issue"
    ACCOUNT_ISSUE = "account_issue"
    SUGGESTION = "suggestion"
    BUG_REPORT = "bug_report"
    OTHER = "other"


class TicketStatus(enum.StrEnum):
    OPEN = "open"
    ANSWERED = "answered"
    CLOSED = "closed"


class SenderRole(enum.StrEnum):
    CUSTOMER = "customer"
    BUSINESS = "business"
    SUPER_ADMIN = "super_admin"


class NotificationKind(enum.StrEnum):
    BOOKING_CREATED = "booking_created"
    BOOKING_CONFIRMED = "booking_confirmed"
    BOOKING_REJECTED = "booking_rejected"
    BOOKING_RESCHEDULED = "booking_rescheduled"
    BOOKING_CANCELLED = "booking_cancelled"
    REMINDER = "reminder"
    THANK_YOU = "thank_you"
    WAITLIST_OFFER = "waitlist_offer"
    NEW_REVIEW = "new_review"
    BUSINESS_APPROVED = "business_approved"
    BUSINESS_REJECTED = "business_rejected"
    NEW_BUSINESS = "new_business"
    TICKET_REPLY = "ticket_reply"
    BROADCAST = "broadcast"
    SYSTEM_ALERT = "system_alert"
    DAILY_DIGEST = "daily_digest"


class DeliveryStatus(enum.StrEnum):
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    SKIPPED = "skipped"


class BroadcastAudience(enum.StrEnum):
    ALL = "all"
    CUSTOMERS = "customers"
    OWNERS = "owners"
    ACTIVE_BUSINESSES = "active_businesses"
    INACTIVE_BUSINESSES = "inactive_businesses"
    CATEGORY = "category"
    CITY = "city"
    BUSINESS = "business"
    USER = "user"
    BUSINESS_CUSTOMERS = "business_customers"


class CampaignStatus(enum.StrEnum):
    DRAFT = "draft"
    RUNNING = "running"
    COMPLETED = "completed"
    STOPPED = "stopped"
    FAILED = "failed"


class RecipientStatus(enum.StrEnum):
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    BLOCKED = "blocked"
    OPTED_OUT = "opted_out"
