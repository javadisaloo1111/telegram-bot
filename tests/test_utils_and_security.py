"""Unit tests for Persian/Jalali helpers, phone validation, HMAC callbacks and QR/export."""
from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from app.utils.export import to_csv, to_excel
from app.utils.persian import (
    fa_num,
    format_price,
    from_local,
    jalali_date,
    parse_jalali_date,
    parse_time,
    to_local,
)
from app.utils.phone import is_valid_mobile, mask_phone, normalize_mobile
from app.utils.qr import make_qr_png
from app.utils.security import (
    pack_callback,
    secure_token,
    unpack_callback,
    validate_image_bytes,
    verify_callback,
)


def test_persian_digits_and_dates():
    assert fa_num(1404) == "۱۴۰۴"
    assert parse_jalali_date("1404/10/15") == date(2026, 1, 5)
    assert parse_jalali_date("۱۴۰۴/۱۰/۱۵") == date(2026, 1, 5)
    assert parse_jalali_date("1404/13/01") is None
    assert parse_time("۰۹:۳۰").strftime("%H:%M") == "09:30"
    assert parse_time("25:00") is None
    assert format_price(150000, "fixed") == "۱۵۰,۰۰۰ تومان"
    assert format_price(None, "call") == "تماس بگیرید"
    assert format_price(None, "negotiable") == "قیمت توافقی"
    assert format_price(0, "fixed") == "رایگان"


def test_timezone_conversion():
    utc = datetime(2026, 6, 21, 5, 30, tzinfo=UTC)
    local = to_local(utc, "Asia/Tehran")
    assert local.hour == 9  # UTC+3:30 in June
    assert from_local(local, "Asia/Tehran") == utc
    assert jalali_date(local.date()).startswith("۱۴۰۵")


@pytest.mark.parametrize("raw,expected", [
    ("09123456789", "09123456789"),
    ("۰۹۱۲۳۴۵۶۷۸۹", "09123456789"),
    ("+98 912 345 6789", "09123456789"),
    ("00989123456789", "09123456789"),
    ("989123456789", "09123456789"),
    ("0912345678", None),
    ("02112345678", None),
    ("091234567890", None),
    ("<script>", None),
])
def test_phone_normalization(raw, expected):
    assert normalize_mobile(raw) == expected
    assert is_valid_mobile(raw) == (expected is not None)
    if expected:
        assert mask_phone(expected) == "0912***6789"


def test_signed_callback_and_tamper_detection():
    token = secure_token(14)
    payload = pack_callback("bap", 123, token)
    assert len(payload) <= 64
    assert unpack_callback(payload) == ("bap", 123, token)
    assert verify_callback(payload)
    tampered = payload[:-1] + ("0" if payload[-1] != "0" else "1")
    assert not verify_callback(tampered)
    with pytest.raises(ValueError):
        unpack_callback("not-signed")


def test_image_validation_and_qr():
    png = make_qr_png("https://t.me/TestBookingBot?start=b_AbCdEf123456")
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert validate_image_bytes(png, max_bytes=len(png)) == "image/png"
    with pytest.raises(ValueError):
        validate_image_bytes(b"<svg onload=alert(1)>", max_bytes=1024)
    with pytest.raises(ValueError):
        validate_image_bytes(png, max_bytes=10)


def test_csv_excel_persian():
    rows = [{"نام": "علی", "مبلغ": 150000}, {"نام": "سارا", "مبلغ": 200000}]
    csv_bytes, csv_name = to_csv(rows, "bookings")
    assert csv_name.endswith(".csv") and csv_bytes.startswith(b"\xef\xbb\xbf")
    assert "۱۵۰۰۰۰" in csv_bytes.decode("utf-8")
    xlsx_bytes, xlsx_name = to_excel(rows, "bookings")
    assert xlsx_name.endswith(".xlsx") and xlsx_bytes.startswith(b"PK")
