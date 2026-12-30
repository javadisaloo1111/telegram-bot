"""Interactive Jalali (Persian solar Hijri) calendar inline keyboard."""
from __future__ import annotations

from datetime import date

import jdatetime
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.keyboards.callback_data import cd
from app.utils.persian import MONTHS_FA, fa_num


def jalali_calendar(
    business_id: int, *, jyear: int | None = None, jmonth: int | None = None,
    available_dates: set[date] | None = None, page: int = 1, op: str = "bkday",
) -> InlineKeyboardMarkup:
    today_j = jdatetime.date.today()
    jyear = jyear or today_j.year
    jmonth = jmonth or today_j.month
    available_dates = available_dates or set()
    cal_ops = {"bkday": "bkcal", "arskday": "arskcal", "bman_day": "bman_cal"}
    cal_op = cal_ops.get(op, "bkcal")

    buttons: list[list[InlineKeyboardButton]] = []
    header = [
        InlineKeyboardButton(text="⬅️", callback_data=cd(cal_op,
                                                              business_id, *prev_month(jyear, jmonth))),
        InlineKeyboardButton(text=f"{MONTHS_FA[jmonth - 1]} {fa_num(jyear)}"),
        InlineKeyboardButton(text="➡️", callback_data=cd(cal_op,
                                                              business_id, *next_month(jyear, jmonth))),
    ]
    buttons.append(header)
    buttons.append([
        InlineKeyboardButton(text=fa_num(day))
        for day in ["ش", "ی", "د", "س", "چ", "پ", "ج"]
    ])
    first = jdatetime.date(jyear, jmonth, 1)
    offset = (first.weekday() + 2) % 7  # Saturday=0
    days_in_month = 31 if jmonth <= 6 else (30 if jmonth <= 11 else (29 if jdatetime.date(jyear, 11, 1).isleap() else 28))
    row: list[InlineKeyboardButton] = [
        InlineKeyboardButton(text=" ") for _ in range(offset)
    ]
    for day in range(1, days_in_month + 1):
        try:
            gdate = jdatetime.date(jyear, jmonth, day).togregorian()
        except ValueError:
            continue
        enabled = gdate in available_dates
        row.append(InlineKeyboardButton(
            text=fa_num(day),
            callback_data=cd(op, business_id, gdate.isoformat(), page) if enabled else None,
        ))
        if len(row) == 7:
            buttons.append(row)
            row = []
    if row:
        while len(row) < 7:
            row.append(InlineKeyboardButton(text=" "))
        buttons.append(row)
    buttons.append([InlineKeyboardButton(text="❌ لغو", callback_data=cd("cxl"))])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def prev_month(jyear: int, jmonth: int) -> tuple[int, int]:
    return (jyear - 1, 12) if jmonth == 1 else (jyear, jmonth - 1)


def next_month(jyear: int, jmonth: int) -> tuple[int, int]:
    return (jyear + 1, 1) if jmonth == 12 else (jyear, jmonth + 1)
