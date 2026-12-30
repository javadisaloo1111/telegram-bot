"""Import all ORM models so Base.metadata is complete."""
from app.database.models.appointment import (
    Appointment,
    AppointmentHold,
    AppointmentNote,
    AppointmentReminder,
    AppointmentStatusHistory,
    CustomerFavoriteBusiness,
    CustomerProfile,
    Waitlist,
)
from app.database.models.business import (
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
    BusinessWorkingInterval,
)
from app.database.models.engagement import Review, ReviewReport
from app.database.models.enums import *  # noqa: F403
from app.database.models.support import SupportMessage, SupportTicket
from app.database.models.system import (
    AuditLog,
    BotSetting,
    BroadcastCampaign,
    BroadcastRecipient,
    Notification,
    SystemLog,
)
from app.database.models.user import AdminPermission, AdminUser, User, UserRole

__all__ = [
    "AdminPermission", "AdminUser", "Appointment", "AppointmentHold", "AppointmentNote",
    "AppointmentReminder", "AppointmentStatusHistory", "AuditLog", "BotSetting",
    "BroadcastCampaign", "BroadcastRecipient", "Business", "BusinessCategory",
    "BusinessHoliday", "BusinessImage", "BusinessLinkVisit", "BusinessOwner",
    "BusinessPublicLink", "BusinessScheduleOverride", "BusinessService",
    "BusinessServiceCategory", "BusinessSetting", "BusinessSocialLink",
    "BusinessWorkingHour", "BusinessWorkingInterval", "CustomerFavoriteBusiness",
    "CustomerProfile", "Notification", "Review", "ReviewReport", "SupportMessage",
    "SupportTicket", "SystemLog", "User", "UserRole", "Waitlist",
]
