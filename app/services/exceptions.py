"""Domain exceptions with safe, user-facing Persian messages."""
from __future__ import annotations

from typing import Any


class DomainError(Exception):
    message = "خطایی رخ داد."

    def __init__(self, message: str | None = None, **extra: Any) -> None:
        super().__init__(message or self.message)
        self.user_message = message or self.message
        self.extra = extra


class ValidationError(DomainError):
    message = "ورودی معتبر نیست. لطفاً دوباره تلاش کنید."


class NotFoundError(DomainError):
    message = "مورد موردنظر یافت نشد."


class AccessDeniedError(DomainError):
    message = "شما به این بخش دسترسی ندارید."


class PolicyError(DomainError):
    message = "این عملیات مطابق قوانین کسب‌وکار امکان‌پذیر نیست."


class BookingConflictError(DomainError):
    message = "بازه انتخاب‌شده پر شده است."

    def __init__(self, message: str | None = None, alternatives: list | None = None, **extra: Any) -> None:
        super().__init__(message, **extra)
        self.alternatives = alternatives or []


class RateLimitError(DomainError):
    message = "تعداد درخواست‌های شما زیاد است. لطفاً چند ثانیه صبر کنید."
