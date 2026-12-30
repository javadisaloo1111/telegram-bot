"""Shared presentation helpers used by handler modules."""
from __future__ import annotations

from contextlib import suppress

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from app.database.models import Appointment, Business, User
from app.database.models.enums import BusinessStatus
from app.localization import t
from app.repositories import BusinessRepository, ReviewRepository
from app.services.access import AccessService
from app.utils.persian import (
    fa_num,
    format_price,
    format_time,
    jalali_date,
    jalali_datetime,
    to_local,
)
from app.utils.text import html_safe, split_message


async def show(
    event: Message | CallbackQuery, text: str, keyboard: InlineKeyboardMarkup | None = None, *,
    photo_file_id: str | None = None, edit: bool = True,
) -> None:
    """Prefer editing the previous message to avoid cluttering the chat."""
    message = event.message if isinstance(event, CallbackQuery) else event
    if isinstance(event, CallbackQuery):
        with suppress(Exception):
            await event.answer()
    chunks = split_message(text)
    for idx, chunk in enumerate(chunks):
        kb = keyboard if idx == len(chunks) - 1 else None
        is_last = idx == len(chunks) - 1
        if photo_file_id and is_last:
            await message.answer_photo(photo_file_id, caption=chunk, reply_markup=kb)
            return
        if edit and is_last and isinstance(event, CallbackQuery) and message.text is not None:
            try:
                await message.edit_text(chunk, reply_markup=kb, disable_web_page_preview=True)
                return
            except TelegramBadRequest:
                pass
        await message.answer(chunk, reply_markup=kb, disable_web_page_preview=True)


async def active_business(session, user: User, fsm=None, *, business_id: int | None = None) -> Business:
    """Resolve the active tenant for an owner (or super admin fallback)."""
    repo = BusinessRepository(session)
    if business_id is not None:
        biz = await repo.get(business_id)
        if not biz:
            from app.services.exceptions import NotFoundError
            raise NotFoundError("کسب‌وکار یافت نشد.")
        if not await AccessService(session, user).is_business_owner(business_id, user):
            from app.services.exceptions import AccessDeniedError
            raise AccessDeniedError("به این کسب‌وکار دسترسی ندارید.")
        if fsm:
            await fsm.update_data(active_business_id=business_id)
        return biz
    saved = None
    if fsm:
        saved = (await fsm.get_data()).get("active_business_id")
    if saved:
        biz = await repo.get(saved)
        if biz and await AccessService(session, user).is_business_owner(biz.id, user):
            return biz
    owned = await repo.by_owner(user.id)
    if not owned:
        from app.services.exceptions import PolicyError
        raise PolicyError("هنوز کسب‌وکاری ثبت نکرده‌اید. با /newbusiness شروع کنید.")
    if fsm:
        await fsm.update_data(active_business_id=owned[0].id)
    return owned[0]


async def appointment_detail_text(session, appt: Appointment, *, business_mode: bool = False) -> str:
    biz_repo = BusinessRepository(session)
    biz = await biz_repo.get(appt.business_id)
    settings = await biz_repo.settings(appt.business_id)
    tz = settings.timezone
    local = to_local(appt.start_at, tz)
    end = to_local(appt.end_at, tz)
    price = format_price(appt.price_snapshot, appt.price_display_snapshot)
    lines = [
        f"🎫 <b>جزئیات رزرو {html_safe(appt.public_code)}</b>",
        f"🏢 کسب‌وکار: {html_safe(biz.name if biz else '—')}",
        f"🛎 خدمت: {html_safe(appt.service_title_snapshot)}",
        f"📅 تاریخ: {jalali_date(local.date()) if local else '—'}",
        f"🕒 ساعت: {format_time(local)} تا {format_time(end)} ({fa_num(appt.duration_minutes)} دقیقه)",
        f"💰 مبلغ: {price}",
        f"👤 مشتری: {html_safe(appt.customer_name)}",
        f"📞 موبایل: {html_safe(appt.phone)}",
        f"📌 وضعیت: {t('appt_' + appt.status.value)}",
        f"🔢 شماره نوبت: {fa_num(appt.queue_number)}",
        f"🕘 ثبت: {jalali_datetime(appt.created_at, tz)}",
        f"🔄 تغییر زمان: {fa_num(appt.reschedule_count)} بار",
    ]
    if business_mode and appt.internal_note:
        lines.append(f"📝 توضیحات داخلی: {html_safe(appt.internal_note)}")
    if appt.customer_note:
        lines.append(f"💬 توضیح مشتری: {html_safe(appt.customer_note)}")
    if biz and biz.address:
        lines.append(f"📍 آدرس: {html_safe(biz.address)}")
    return "\n".join(lines)


async def business_page_text(session, business: Business) -> str:
    biz_repo = BusinessRepository(session)
    settings = await biz_repo.settings(business.id)
    rating, count = await ReviewRepository(session).rating_summary(business.id)
    accepting = t("accepting_yes") if settings.allow_online_booking and business.status == BusinessStatus.ACTIVE else t("accepting_no")
    parts = [
        f"🏢 <b>{html_safe(business.name)}</b>",
        f"🏷 صنف: {html_safe(business.category_label)}",
        "",
        html_safe(business.description or "—"),
        "",
        f"📍 {html_safe(business.address or 'آدرس ثبت نشده')}",
        f"📞 {html_safe(business.phone)}",
        f"⭐ امتیاز: {fa_num(rating)} ({fa_num(count)} نظر)",
        f"📌 وضعیت رزرو: {accepting}",
    ]
    if business.instagram:
        parts.append(f"📷 اینستاگرام: {html_safe(business.instagram)}")
    if business.website:
        parts.append(f"🌐 وب‌سایت: {html_safe(business.website)}")
    return "\n".join(parts)


async def send_notification_queue(session, bot=None) -> int:
    """Flush queued DB notifications when a bot instance is available."""
    from app.services import NotificationService
    stats = await NotificationService(session, bot).flush_notifications()
    return stats["sent"] + stats["failed"] + stats["skipped"]
