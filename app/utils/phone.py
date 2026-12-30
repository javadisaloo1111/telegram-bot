"""Iranian mobile phone validation and normalization."""
from __future__ import annotations

import re

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")


def normalize_mobile(raw: str) -> str | None:
    """Return canonical 11-digit `09xxxxxxxxx` or None if invalid."""
    if not raw:
        return None
    s = raw.strip().translate(_DIGITS)
    s = re.sub(r"[\s\-().]", "", s)
    s = s.replace("+98", "0").replace("0098", "0").replace("98", "0") if s.startswith(("+98", "0098", "98")) else s
    if s.startswith("098"):
        s = "0" + s[3:]
    if not re.fullmatch(r"09\d{9}", s):
        return None
    return s


def is_valid_mobile(raw: str) -> bool:
    return normalize_mobile(raw) is not None


def mask_phone(phone: str) -> str:
    if len(phone) == 11:
        return phone[:4] + "***" + phone[-4:]
    return "***"
