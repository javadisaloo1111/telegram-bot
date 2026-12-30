"""Customer panel: my bookings, favorites, business pages, gallery, reviews & waitlist."""
from __future__ import annotations

from aiogram import Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup

from app.database.models import CustomerFavoriteBusiness
from app.database.models.enums import WaitlistStatus
from app.handlers.helpers import business_page_text, show
from app.keyboards.callback_data import args_of, cd
from app.keyboards.inline import back, business_card, business_services
from app.localization import t
from app.repositories import AppointmentRepository, BusinessRepository
from app.services import ReviewService, WaitlistService
from app.utils.pagination import paginate
from app.utils.persian import fa_num, format_price, jalali_date
from app.utils.text import html_safe

router = Router(name="customer-profile")


async def render_my_bookings(event, session, user, *, scope: str = "all", page: int = 1):
    repo = AppointmentRepository(session)
    upcoming = True if scope == "up" else False if scope == "hist" else None
    rows = await repo.by_user(user.id, upcoming=upcoming, limit=1000)
    pg = paginate(rows, page, per_page=6)
    lines = [t("btn_my_appointments"), ""]
    kb_rows = []
    for appt in pg.items:
        biz = await BusinessRepository(session).get(appt.business_id)
        label = f"{appt.public_code} • {biz.name if biz else '—'} • {jalali_date(appt.start_at.date())}"
        kb_rows.append([InlineKeyboardButton(text=label, callback_data=cd("adet", appt.id))])
    kb_rows.append([
        InlineKeyboardButton(text="📅 آینده", callback_data=cd("myb", "up", 1)),
        InlineKeyboardButton(text="📜 تاریخچه", callback_data=cd("myb", "hist", 1)),
        InlineKeyboardButton(text="همه", callback_data=cd("myb", "all", 1)),
    ])
    if pg.page > 1:
        kb_rows.append([InlineKeyboardButton(text=t("btn_prev_page"), callback_data=cd("myb", scope, pg.page - 1))])
    if pg.page < pg.total_pages:
        kb_rows.append([InlineKeyboardButton(text=t("btn_next_page"), callback_data=cd("myb", scope, pg.page + 1))])
    kb_rows.append([InlineKeyboardButton(text=t("btn_back"), callback_data=cd("m", "cust"))])
    if not pg.items:
        lines.append(t("appointments_empty"))
    else:
        lines.append(f"{t('page_indicator', page=fa_num(pg.page), total=fa_num(pg.total_pages))}\n")
        lines.append("برای جزئیات هر رزرو، روی آن کلیک کنید.")
    await show(event, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=kb_rows))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("myb",))
async def my_bookings_cb(callback: CallbackQuery, session, user, **data):
    args = args_of(callback.data)
    await render_my_bookings(callback, session, user, scope=str(args[1]), page=int(args[2]) if len(args) > 2 else 1)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("fav",))
async def favorites_cb(callback: CallbackQuery, session, user, **data):
    entries = await AppointmentRepository(session).favorites(user.id)
    rows = [[InlineKeyboardButton(text=e.business.name, callback_data=cd("bc", e.business_id))]
            for e in entries if e.business]
    rows.append([InlineKeyboardButton(text=t("btn_back"), callback_data=cd("m", "cust"))])
    text = t("favorites_empty") if not rows else t("btn_favorites")
    await show(callback, text, InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bfav",))
async def toggle_favorite_cb(callback: CallbackQuery, session, user, **data):
    bid = int(args_of(callback.data)[1])
    repo = AppointmentRepository(session)
    fav = await repo.favorite(user.id, bid)
    if fav:
        await session.delete(fav)
        msg = t("favorites_removed")
    else:
        session.add(CustomerFavoriteBusiness(user_id=user.id, business_id=bid))
        msg = t("favorites_added")
    await session.flush()
    biz = await BusinessRepository(session).get(bid)
    await show(callback, msg + "\n\n" + await business_page_text(session, biz),
               await _business_card_kb(session, user, biz))


async def _business_card_kb(session, user, biz):
    from app.services import ReviewService
    rating, count = await ReviewService(session, user).reviews.rating_summary(biz.id)
    fav = await AppointmentRepository(session).favorite(user.id, biz.id)
    return business_card(biz, is_favorite=bool(fav), avg_rating=rating, reviews=count)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bc",))
async def business_card_cb(callback: CallbackQuery, session, user, **data):
    bid = int(args_of(callback.data)[1])
    biz = await BusinessRepository(session).get(bid)
    if not biz:
        await callback.answer(t("no_businesses"), show_alert=True)
        return
    await show(callback, await business_page_text(session, biz), await _business_card_kb(session, user, biz))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bsvc",))
async def business_services_cb(callback: CallbackQuery, session, **data):
    args = args_of(callback.data)
    bid, page = int(args[1]), int(args[2]) if len(args) > 2 else 1
    services = await BusinessRepository(session).services(bid, active_only=True)
    pg = paginate(services, page, per_page=8)
    lines = [f"🛎 خدمات {html_safe((await BusinessRepository(session).get(bid)).name)}", ""]
    for s in pg.items:
        lines.append(f"• <b>{html_safe(s.title)}</b> — {fa_num(s.duration_minutes)} دقیقه — {format_price(s.price, s.price_display_mode)}")
    if not pg.items:
        lines.append(t("no_services"))
    await show(callback, "\n".join(lines), business_services(bid, services, pg))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("binfo",))
async def business_info_cb(callback: CallbackQuery, session, **data):
    args = args_of(callback.data)
    bid, kind = int(args[1]), str(args[2])
    biz = await BusinessRepository(session).get(bid)
    if not biz:
        await callback.answer(t("no_businesses"), show_alert=True)
        return
    if kind == "addr":
        text = f"📍 <b>{html_safe(biz.name)}</b>\n\nآدرس: {html_safe(biz.address or '—')}\nشهر: {html_safe(biz.city or '—')}"
        if biz.latitude and biz.longitude:
            kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
                text="🗺 نمایش روی نقشه",
                url=f"https://www.google.com/maps/search/?api=1&query={biz.latitude},{biz.longitude}")],
                [InlineKeyboardButton(text=t("btn_back"), callback_data=cd("bc", bid))]])
            await show(callback, text, kb)
            return
        await show(callback, text, back("bc", bid))
    elif kind == "cont":
        lines = [f"📞 <b>{html_safe(biz.name)}</b>", f"تلفن: {html_safe(biz.phone)}"]
        if biz.instagram:
            lines.append(f"اینستاگرام: {html_safe(biz.instagram)}")
        if biz.website:
            lines.append(f"وب‌سایت: {html_safe(biz.website)}")
        for link in await BusinessRepository(session).social_links(bid):
            lines.append(f"{html_safe(link.platform)}: {html_safe(link.url)}")
        await show(callback, "\n".join(lines), back("bc", bid))
    elif kind == "gal":
        images = await BusinessRepository(session).images(bid)
        if not images:
            await show(callback, "تصاویری برای این کسب‌وکار بارگذاری نشده است.", back("bc", bid))
            return
        kb_rows = [[InlineKeyboardButton(text=f"🖼 تصویر {fa_num(i)}", callback_data=cd("bgal", bid, img.id))]
                   for i, img in enumerate(images, 1)]
        kb_rows.append([InlineKeyboardButton(text=t("btn_back"), callback_data=cd("bc", bid))])
        await show(callback, f"🖼 گالری تصاویر ({fa_num(len(images))})", InlineKeyboardMarkup(inline_keyboard=kb_rows))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bgal",))
async def gallery_image_cb(callback: CallbackQuery, session, **data):
    args = args_of(callback.data)
    bid, img_id = int(args[1]), int(args[2])
    images = await BusinessRepository(session).images(bid)
    img = next((i for i in images if i.id == img_id), None)
    if not img:
        await callback.answer(t("error_validation"), show_alert=True)
        return
    await callback.message.answer_photo(img.file_id, caption=img.caption, reply_markup=back("binfo", bid, "gal"))
    await callback.answer()


@router.callback_query(lambda c: args_of(c.data)[:1] == ("revlist",))
async def review_eligible_cb(callback: CallbackQuery, session, user, **data):
    bid = int(args_of(callback.data)[1])
    appts = await ReviewService(session, user).eligible_appointments(user.id)
    own = [a for a in appts if a.business_id == bid]
    if not own:
        await show(callback, t("review_not_eligible"), back("bc", bid))
        return
    rows = [[InlineKeyboardButton(
        text=f"⭐ رزرو {a.public_code} — {jalali_date(a.start_at.date())}",
        callback_data=cd("arev", a.id))] for a in own]
    rows.append([InlineKeyboardButton(text=t("btn_back"), callback_data=cd("bc", bid))])
    await show(callback, "برای کدام رزرو می‌خواهید نظر ثبت کنید؟", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("wlist",))
async def waitlist_my_cb(callback: CallbackQuery, session, user, **data):
    entries = await WaitlistService(session, user).my_entries(user.id)
    rows = []
    for e in entries:
        biz = await BusinessRepository(session).get(e.business_id)
        rows.append([InlineKeyboardButton(
            text=f"{biz.name if biz else '—'} • {jalali_date(e.desired_date)} • {e.status.value}",
            callback_data=cd("wlclaim", e.id) if e.status == WaitlistStatus.OFFERED else cd("wlist", 1),
        )])
    rows.append([InlineKeyboardButton(text=t("btn_back"), callback_data=cd("m", "cust"))])
    await show(callback, "⏳ لیست انتظار شما", InlineKeyboardMarkup(inline_keyboard=rows))
