"""Inline keyboards for every interactive menu, list and wizard action."""
from __future__ import annotations

from datetime import date

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.database.models import Appointment, Business, BusinessService, User
from app.database.models.enums import AppointmentStatus
from app.keyboards.callback_data import cd
from app.localization import t
from app.utils.pagination import Page
from app.utils.persian import fa_num, format_time, to_local

from .calendar import jalali_calendar

NAV = [InlineKeyboardButton(text=t("btn_back"), callback_data=cd("m", "root"))]
CANCEL = [InlineKeyboardButton(text=t("btn_cancel"), callback_data=cd("cxl"))]


def _kb(rows: list[list[InlineKeyboardButton]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=rows)


def main_menu(is_super_admin: bool) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=t("welcome_owner"), callback_data=cd("breg"))],
        [InlineKeyboardButton(text=t("welcome_customer"), callback_data=cd("m", "cust"))],
        [InlineKeyboardButton(text=t("welcome_my_bookings"), callback_data=cd("myb", "up", 1))],
        [InlineKeyboardButton(text=t("welcome_help"), callback_data=cd("help"))],
        [InlineKeyboardButton(text=t("btn_support"), callback_data=cd("sup"))],
    ]
    if is_super_admin:
        rows.append([InlineKeyboardButton(text=t("welcome_superadmin"), callback_data=cd("m", "admin"))])
    return _kb(rows)


def customer_menu() -> InlineKeyboardMarkup:
    return _kb([
        [InlineKeyboardButton(text=t("btn_my_appointments"), callback_data=cd("myb", "all", 1))],
        [InlineKeyboardButton(text=t("btn_upcoming"), callback_data=cd("myb", "up", 1)),
         InlineKeyboardButton(text=t("btn_history"), callback_data=cd("myb", "hist", 1))],
        [InlineKeyboardButton(text=t("btn_favorites"), callback_data=cd("fav"))],
        [InlineKeyboardButton(text=t("btn_notifications"), callback_data=cd("nset"))],
        [InlineKeyboardButton(text=t("btn_edit_profile"), callback_data=cd("pedit"))],
        [InlineKeyboardButton(text=t("btn_rules"), callback_data=cd("rules"))],
        [InlineKeyboardButton(text=t("btn_support"), callback_data=cd("sup"))],
        NAV,
    ])


def business_menu(business: Business) -> InlineKeyboardMarkup:
    bid = business.id
    return _kb([
        [InlineKeyboardButton(text=t("btn_dashboard"), callback_data=cd("bdash", bid)),
         InlineKeyboardButton(text=t("btn_bookings"), callback_data=cd("bbook", bid, "all", 1))],
        [InlineKeyboardButton(text=t("btn_services"), callback_data=cd("bsvc_m", bid)),
         InlineKeyboardButton(text=t("btn_schedule"), callback_data=cd("bsch", bid))],
        [InlineKeyboardButton(text=t("btn_customers"), callback_data=cd("bcust", bid, 1))],
        [InlineKeyboardButton(text=t("btn_business_profile"), callback_data=cd("bprof", bid)),
         InlineKeyboardButton(text=t("btn_link_qr"), callback_data=cd("blink", bid))],
        [InlineKeyboardButton(text=t("btn_settings_booking"), callback_data=cd("bset", bid)),
         InlineKeyboardButton(text=t("btn_notifications"), callback_data=cd("bnotif", bid))],
        [InlineKeyboardButton(text=t("btn_reports"), callback_data=cd("brep", bid)),
         InlineKeyboardButton(text=t("btn_broadcast"), callback_data=cd("bbc", bid))],
        [InlineKeyboardButton(text=t("btn_support"), callback_data=cd("sup"))],
        NAV,
    ])


def admin_menu() -> InlineKeyboardMarkup:
    return _kb([
        [InlineKeyboardButton(text=t("btn_admin_dashboard"), callback_data=cd("adash", "today"))],
        [InlineKeyboardButton(text=t("btn_admin_businesses"), callback_data=cd("abiz", "all", 1))],
        [InlineKeyboardButton(text=t("btn_admin_users"), callback_data=cd("ausr", 1))],
        [InlineKeyboardButton(text=t("btn_admin_all_bookings"), callback_data=cd("aall", 1))],
        [InlineKeyboardButton(text=t("btn_admin_categories"), callback_data=cd("acat"))],
        [InlineKeyboardButton(text=t("btn_admin_broadcast"), callback_data=cd("abc"))],
        [InlineKeyboardButton(text=t("btn_admin_notifications"), callback_data=cd("anot"))],
        [InlineKeyboardButton(text=t("btn_admin_stats"), callback_data=cd("astat", "month"))],
        [InlineKeyboardButton(text=t("btn_admin_access"), callback_data=cd("aacc"))],
        [InlineKeyboardButton(text=t("btn_admin_settings"), callback_data=cd("aset"))],
        [InlineKeyboardButton(text=t("btn_admin_logs"), callback_data=cd("alog", "errors", 1))],
        [InlineKeyboardButton(text=t("btn_admin_support"), callback_data=cd("asup", "open", 1))],
        NAV,
    ])


def back(op: str, *args) -> InlineKeyboardMarkup:
    return _kb([[InlineKeyboardButton(text=t("btn_back"), callback_data=cd(op, *args))]])


def confirm_cancel(confirm_op: str, *args) -> InlineKeyboardMarkup:
    return _kb([
        [InlineKeyboardButton(text=t("btn_confirm"), callback_data=cd(confirm_op, *args)),
         InlineKeyboardButton(text=t("btn_cancel"), callback_data=cd("cxl"))],
    ])


def business_card(business: Business, *, is_favorite: bool = False,
                  avg_rating: float = 0.0, reviews: int = 0) -> InlineKeyboardMarkup:
    bid = business.id
    return _kb([
        [InlineKeyboardButton(text=t("btn_book_appointment"), callback_data=cd("bk", bid))],
        [InlineKeyboardButton(text=t("btn_view_services"), callback_data=cd("bsvc", bid, 1)),
         InlineKeyboardButton(text=t("btn_address"), callback_data=cd("binfo", bid, "addr"))],
        [InlineKeyboardButton(text=t("btn_contact"), callback_data=cd("binfo", bid, "cont")),
         InlineKeyboardButton(text=t("btn_gallery"), callback_data=cd("binfo", bid, "gal"))],
        [InlineKeyboardButton(text=t("btn_remove_favorite") if is_favorite else t("btn_add_favorite"),
                              callback_data=cd("bfav", bid))],
        [InlineKeyboardButton(text=t("btn_leave_review"), callback_data=cd("revlist", bid))],
        NAV,
    ])


def business_services(business_id: int, services: list[BusinessService], page: Page) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(
        text=f"{s.title} — {fa_num(s.duration_minutes)}د",
        callback_data=cd("bksvc", business_id, s.id),
    )] for s in services]
    rows += _pagination("bsvc", page, business_id)
    rows.append([InlineKeyboardButton(text=t("btn_book_appointment"), callback_data=cd("bk", business_id))])
    rows.append(NAV)
    return _kb(rows)


def _pagination(op: str, page: Page, *args) -> list[list[InlineKeyboardButton]]:
    if page.total_pages <= 1:
        return []
    row = []
    if page.page > 1:
        row.append(InlineKeyboardButton(text=t("btn_prev_page"), callback_data=cd(op, *args, page.page - 1)))
    row.append(InlineKeyboardButton(text=fa_num(f"{page.page}/{page.total_pages}")))
    if page.page < page.total_pages:
        row.append(InlineKeyboardButton(text=t("btn_next_page"), callback_data=cd(op, *args, page.page + 1)))
    return [row]


def booking_services(business_id: int, services: list[BusinessService], page: Page) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=s.title, callback_data=cd("bksvc", business_id, s.id))]
            for s in services]
    rows += _pagination("bk", page, business_id)
    rows.append(NAV)
    return _kb(rows)


def booking_calendar(business_id: int, jyear: int | None, jmonth: int | None,
                     available: set[date]) -> InlineKeyboardMarkup:
    return jalali_calendar(business_id, jyear=jyear, jmonth=jmonth, available_dates=available)


def booking_times(business_id: int, day: date, slots: list, *, waitlist: bool = False) -> InlineKeyboardMarkup:
    rows = []
    for i in range(0, len(slots), 3):
        row = []
        for slot in slots[i: i + 3]:
            local = to_local(slot.start_at, "Asia/Tehran")
            label = f"{format_time(local)} ({fa_num(slot.remaining)})"
            row.append(InlineKeyboardButton(text=label, callback_data=cd("bktm", business_id, slot.start_at.isoformat())))
        rows.append(row)
    if waitlist:
        rows.append([InlineKeyboardButton(text=t("booking_waitlist_join"),
                                          callback_data=cd("wljoin", business_id, day.isoformat()))])
    rows.append([InlineKeyboardButton(text="📅 تغییر تاریخ", callback_data=cd("bk", business_id))])
    rows.append(NAV)
    return _kb(rows)


def booking_summary_keyboard() -> InlineKeyboardMarkup:
    return _kb([
        [InlineKeyboardButton(text=t("btn_final_confirm"), callback_data=cd("bkcnf"))],
        [InlineKeyboardButton(text=t("btn_edit_info"), callback_data=cd("bkedt")),
         InlineKeyboardButton(text=t("btn_cancel_booking_flow"), callback_data=cd("cxl"))],
    ])


def appointment_actions(appt: Appointment, *, business_mode: bool = False,
                        can_cancel: bool = True, can_reschedule: bool = True) -> InlineKeyboardMarkup:
    rows = []
    if business_mode:
        if appt.status in (AppointmentStatus.PENDING,):
            rows.append([
                InlineKeyboardButton(text=t("btn_approve"), callback_data=cd("bast", appt.id, "confirmed")),
                InlineKeyboardButton(text=t("btn_reject"), callback_data=cd("bast", appt.id, "rejected")),
            ])
        if appt.status == AppointmentStatus.CONFIRMED:
            rows.append([
                InlineKeyboardButton(text=t("btn_complete"), callback_data=cd("bast", appt.id, "completed")),
                InlineKeyboardButton(text=t("btn_no_show"), callback_data=cd("bast", appt.id, "no_show")),
            ])
        if appt.status in (AppointmentStatus.PENDING, AppointmentStatus.CONFIRMED):
            rows.append([
                InlineKeyboardButton(text=t("btn_reschedule_admin"), callback_data=cd("arsk", appt.id)),
                InlineKeyboardButton(text=t("btn_cancel"), callback_data=cd("bast", appt.id, "cancelled_business")),
            ])
        rows.append([InlineKeyboardButton(text="📝 توضیحات داخلی", callback_data=cd("bnote", appt.id))])
    else:
        actions = [InlineKeyboardButton(text=t("btn_appointment_detail"), callback_data=cd("adet", appt.id))]
        if can_reschedule and appt.status in (AppointmentStatus.PENDING, AppointmentStatus.CONFIRMED):
            actions.append(InlineKeyboardButton(text=t("btn_appointment_reschedule"), callback_data=cd("arsk", appt.id)))
        if can_cancel and appt.status in (AppointmentStatus.PENDING, AppointmentStatus.CONFIRMED):
            actions.append(InlineKeyboardButton(text=t("btn_appointment_cancel"), callback_data=cd("acan", appt.id)))
        rows.append(actions)
        if appt.status == AppointmentStatus.COMPLETED:
            rows.append([InlineKeyboardButton(text=t("btn_appointment_review"), callback_data=cd("arev", appt.id))])
    rows.append(NAV)
    return _kb(rows)


def business_selector(businesses: list[Business], active_id: int | None) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(
        text=("✅ " if b.id == active_id else "") + b.name,
        callback_data=cd("bsw", b.id),
    )] for b in businesses]
    rows.append([InlineKeyboardButton(text=t("btn_add_service") + " / ثبت کسب‌وکار جدید", callback_data=cd("breg"))])
    rows.append(NAV)
    return _kb(rows)


def admin_businesses(businesses: list[Business], page: Page, status_filter: str) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=f"#{b.id} {b.name} ({b.status.value})",
                                  callback_data=cd("abiz_det", b.id))] for b in businesses]
    filters = [
        InlineKeyboardButton(text=label, callback_data=cd("abiz", key, 1))
        for key, label in [("all", "همه"), ("pending", "در انتظار"), ("active", "فعال"),
                           ("blocked", "مسدود"), ("rejected", "ردشده")]
    ]
    rows.append(filters[:3])
    rows.append(filters[3:])
    rows += _pagination("abiz", page, status_filter)
    rows.append(NAV)
    return _kb(rows)


def admin_business_detail(business: Business) -> InlineKeyboardMarkup:
    bid = business.id
    return _kb([
        [InlineKeyboardButton(text="✅ تأیید", callback_data=cd("abiz_st", bid, "active")),
         InlineKeyboardButton(text="❌ رد", callback_data=cd("abiz_st", bid, "rejected"))],
        [InlineKeyboardButton(text="⛔ مسدود", callback_data=cd("abiz_st", bid, "blocked")),
         InlineKeyboardButton(text="🔓 رفع مسدودی", callback_data=cd("abiz_st", bid, "active"))],
        [InlineKeyboardButton(text="🔄 تولید لینک", callback_data=cd("blink_reg", bid)),
         InlineKeyboardButton(text="🗑 حذف منطقی", callback_data=cd("abiz_del", bid))],
        [InlineKeyboardButton(text="📝 توضیحات مدیریتی", callback_data=cd("abiz_note", bid))],
        [InlineKeyboardButton(text=t("btn_back"), callback_data=cd("abiz", "all", 1))],
    ])


def admin_users(users: list[User], page: Page) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=f"#{u.id} {u.full_name} ({u.telegram_id})",
                                  callback_data=cd("ausr_det", u.id))] for u in users]
    rows += _pagination("ausr", page)
    rows.append(NAV)
    return _kb(rows)


def admin_user_detail(user: User, is_admin: bool) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(
        text="🔓 رفع مسدودی" if not user.is_active else "⛔ مسدودسازی",
        callback_data=cd("ausr_blk", user.id),
    )]]
    if is_admin:
        rows.append([InlineKeyboardButton(text="❌ حذف دسترسی مدیر",
                                          callback_data=cd("ausr_radm", user.telegram_id))])
    else:
        rows.append([InlineKeyboardButton(text="🛡 اعطای دسترسی مدیر",
                                          callback_data=cd("aacc"))])
    rows.append([InlineKeyboardButton(text="📝 یادداشت / پیام", callback_data=cd("ausr_msg", user.id))])
    rows.append([InlineKeyboardButton(text=t("btn_back"), callback_data=cd("ausr", 1))])
    return _kb(rows)


def support_categories(prefix: str = "sup_new") -> InlineKeyboardMarkup:
    labels = {
        "booking_issue": "مشکل رزرو", "business_issue": "مشکل ثبت کسب‌وکار",
        "qr_issue": "مشکل QR Code", "account_issue": "مشکل حساب کاربری",
        "suggestion": "پیشنهاد", "bug_report": "گزارش خطا", "other": "سایر موارد",
    }
    rows = [[InlineKeyboardButton(text=label, callback_data=cd(prefix, key))]
            for key, label in labels.items()]
    rows.append([InlineKeyboardButton(text=t("btn_my_tickets"), callback_data=cd("sup_my", 1))])
    rows.append(NAV)
    return _kb(rows)


def broadcast_audiences() -> InlineKeyboardMarkup:
    labels = [
        ("all", "تمام کاربران"), ("customers", "تمام مشتریان"), ("owners", "تمام صاحبان کسب‌وکار"),
        ("active_businesses", "کسب‌وکارهای فعال"), ("inactive_businesses", "کسب‌وکارهای غیرفعال"),
        ("category", "یک صنف خاص"), ("city", "کاربران یک شهر"), ("business", "یک کسب‌وکار خاص"),
        ("user", "یک کاربر خاص"),
    ]
    rows = [[InlineKeyboardButton(text=label, callback_data=cd("abc_aud", key))] for key, label in labels]
    rows.append(NAV)
    return _kb(rows)
