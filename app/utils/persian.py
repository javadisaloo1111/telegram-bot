"""Persian digits, Jalali calendar formatting and toman money display."""
from __future__ import annotations

from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

import jdatetime

FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
WEEKDAYS_FA = ["شنبه", "یکشنبه", "دوشنبه", "سه‌شنبه", "چهارشنبه", "پنج‌شنبه", "جمعه"]
MONTHS_FA = [
    "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
    "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند",
]


def fa_num(value: object) -> str:
    return str(value).translate(FA_DIGITS)


def to_local(utc_dt: datetime | None, tz_name: str = "Asia/Tehran") -> datetime | None:
    if utc_dt is None:
        return None
    if utc_dt.tzinfo is None:
        utc_dt = utc_dt.replace(tzinfo=UTC)
    return utc_dt.astimezone(ZoneInfo(tz_name))


def from_local(local_dt: datetime, tz_name: str = "Asia/Tehran") -> datetime:
    return local_dt.replace(tzinfo=ZoneInfo(tz_name)).astimezone(UTC)


def jalali_date(d: date | datetime, *, digits: bool = True) -> str:
    jd = jdatetime.date.fromgregorian(date=d) if isinstance(d, date) and not isinstance(d, datetime) else jdatetime.datetime.fromgregorian(datetime=d)
    text = f"{jd.year:04d}/{jd.month:02d}/{jd.day:02d}"
    return fa_num(text) if digits else text


def jalali_datetime(dt: datetime | None, tz_name: str = "Asia/Tehran") -> str:
    local = to_local(dt, tz_name)
    if local is None:
        return "—"
    jd = jdatetime.datetime.fromgregorian(datetime=local)
    return fa_num(f"{jd.year:04d}/{jd.month:02d}/{jd.day:02d} — {local:%H:%M}")


def jalali_month_name(jyear: int, jmonth: int) -> str:
    return MONTHS_FA[jmonth - 1] if 1 <= jmonth <= 12 else ""


def weekday_fa(d: date) -> str:
    """Iranian weekday: Saturday=0 ... Friday=6."""
    return WEEKDAYS_FA[(d.weekday() + 2) % 7]


def iranian_weekday(d: date) -> int:
    return (d.weekday() + 2) % 7


def format_time(t: time | datetime | None, *, digits: bool = True) -> str:
    if t is None:
        return "—"
    text = t.strftime("%H:%M")
    return fa_num(text) if digits else text


def format_price(price: int | None, mode: str = "fixed") -> str:
    if mode == "call":
        return "تماس بگیرید"
    if mode == "negotiable":
        return "قیمت توافقی"
    if price is None:
        return "قیمت توافقی"
    if price == 0:
        return "رایگان"
    return f"{fa_num(f'{price:,}')} تومان"


def parse_jalali_date(text: str) -> date | None:
    """Parse YYYY/MM/DD Jalali (Persian or Latin digits) into Gregorian date."""
    cleaned = text.strip().translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹/", "0123456789/"))
    parts = cleaned.replace("-", "/").split("/")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return None
    try:
        return jdatetime.date(int(parts[0]), int(parts[1]), int(parts[2])).togregorian()
    except ValueError:
        return None


def parse_time(text: str) -> time | None:
    cleaned = text.strip().translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹:", "0123456789:"))
    parts = cleaned.split(":")
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        return None
    try:
        return time(int(parts[0]), int(parts[1]))
    except ValueError:
        return None
