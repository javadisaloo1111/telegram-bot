"""Role-specific Telegram Reply Keyboards (RTL Persian)."""
from __future__ import annotations

from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

from app.localization import t


def root_keyboard(is_super_admin: bool = False) -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton(text=t("welcome_owner")), KeyboardButton(text=t("welcome_customer"))],
        [KeyboardButton(text=t("welcome_my_bookings")), KeyboardButton(text=t("welcome_help"))],
    ]
    if is_super_admin:
        rows.append([KeyboardButton(text=t("welcome_superadmin"))])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True, is_persistent=False)


def customer_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=t("btn_my_appointments")), KeyboardButton(text=t("btn_favorites"))],
            [KeyboardButton(text=t("btn_notifications")), KeyboardButton(text=t("btn_support"))],
            [KeyboardButton(text="☰ منو")],
        ],
        resize_keyboard=True,
    )


def business_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=t("btn_dashboard")), KeyboardButton(text=t("btn_bookings"))],
            [KeyboardButton(text=t("btn_services")), KeyboardButton(text=t("btn_schedule"))],
            [KeyboardButton(text=t("btn_customers")), KeyboardButton(text=t("btn_link_qr"))],
            [KeyboardButton(text="☰ منو")],
        ],
        resize_keyboard=True,
    )


def admin_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=t("btn_admin_dashboard")), KeyboardButton(text=t("btn_admin_businesses"))],
            [KeyboardButton(text=t("btn_admin_all_bookings")), KeyboardButton(text=t("btn_admin_support"))],
            [KeyboardButton(text="☰ منو")],
        ],
        resize_keyboard=True,
    )


def cancel_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=t("btn_cancel"))]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )
