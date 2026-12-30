"""Business owner panel: dashboard, profile, deep link/QR, settings, reports, broadcasts."""
from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from app.handlers.helpers import active_business, show
from app.keyboards.callback_data import args_of, cd
from app.keyboards.inline import back, business_menu, business_selector
from app.localization import t
from app.repositories import BusinessRepository
from app.services import (
    BusinessService,
    ReportService,
    SettingsService,
)
from app.services.exceptions import DomainError
from app.states import AdminFlow, ProfileEdit
from app.utils.persian import fa_num
from app.utils.text import html_safe

router = Router(name="business-panel")

PROFILE_FIELDS = [
    ("name", "نام تجاری"), ("owner_name", "نام صاحب کسب‌وکار"),
    ("description", "توضیحات"), ("phone", "شماره تماس"),
    ("city", "شهر"), ("address", "آدرس"),
    ("instagram", "آیدی اینستاگرام"), ("website", "وب‌سایت"),
    ("booking_rules", "قوانین رزرو"),
]

BOOL_SETTINGS = [
    ("allow_online_booking", "رزرو آنلاین"),
    ("auto_approve_bookings", "تأیید خودکار رزروها"),
    ("allow_cancellation", "امکان لغو توسط مشتری"),
    ("allow_reschedule", "امکان تغییر زمان"),
    ("same_day_booking_allowed", "رزرو در همان روز"),
    ("waitlist_enabled", "لیست انتظار"),
    ("reviews_enabled", "نظرات و امتیازدهی"),
    ("daily_digest_enabled", "گزارش روزانه رزروها"),
]
INT_SETTINGS = [
    ("cancel_min_hours", "حداقل ساعت قبل از لغو", 0, 168),
    ("reschedule_min_hours", "حداقل ساعت قبل از تغییر زمان", 0, 168),
    ("max_reschedules", "حداکثر تعداد تغییر زمان", 0, 20),
    ("min_lead_minutes", "حداقل زمان قبل از رزرو (دقیقه)", 0, 1440),
    ("max_advance_days", "بازه پیش‌روی رزرو (روز)", 1, 365),
    ("max_active_bookings_per_customer", "حداکثر رزرو فعال هر مشتری", 1, 50),
    ("slot_hold_minutes", "مدت نگهداری موقت نوبت (دقیقه)", 1, 60),
    ("waitlist_offer_minutes", "مدت پاسخ به لیست انتظار (دقیقه)", 1, 60),
]


@router.message(Command("business"))
@router.callback_query(lambda c: args_of(c.data)[:1] == ("bm",))
async def business_home(event, session, user, state: FSMContext, **data):
    owned = await BusinessRepository(session).by_owner(user.id)
    if not owned:
        await show(event, "هنوز کسب‌وکاری ثبت نکرده‌اید. با دستور /newbusiness شروع کنید.")
        return
    if len(owned) > 1 and (isinstance(event, CallbackQuery)):
        await show(event, "🏢 کسب‌وکار فعال را انتخاب کنید:", business_selector(owned, None))
        return
    biz = owned[0]
    await state.update_data(active_business_id=biz.id)
    await show(event, t("business_menu", name=biz.name, status=biz.status.value), business_menu(biz))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bdash",))
async def dashboard_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    bid = int(args_of(callback.data)[1])
    biz = await active_business(session, user, state, business_id=bid)
    report = await ReportService(session, user).business_report(biz.id, period="month")
    settings = await BusinessRepository(session).settings(biz.id)
    text = (
        f"📊 <b>داشبورد «{html_safe(biz.name)}»</b>\n\n"
        f"📅 امروز: {fa_num(report['today'])} رزرو\n"
        f"📆 این ماه: {fa_num(report['period'])} رزرو\n"
        f"👥 مشتریان: {fa_num(report['total_customers'])} ({fa_num(report['new_customers'])} جدید)\n"
        f"💰 مبلغ رزروشده: {fa_num(report['booked_amount'])} تومان\n"
        f"💵 مبلغ تکمیل‌شده: {fa_num(report['completed_amount'])} تومان\n"
        f"⭐ امتیاز: {fa_num(report['rating'])} ({fa_num(report['reviews'])} نظر)\n"
        f"📉 نرخ لغو: {fa_num(report['cancel_rate'])}%\n"
        f"🔗 ورودی لینک: {fa_num(report['visits'])} ({fa_num(report['unique'])} یکتا)\n"
        f"📌 وضعیت: {t('status_' + biz.status.value)} | رزرو آنلاین: {'فعال' if settings.allow_online_booking else 'غیرفعال'}"
    )
    await show(callback, text, business_menu(biz))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bprof",))
async def profile_menu_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    bid = int(args_of(callback.data)[1])
    biz = await active_business(session, user, state, business_id=bid)
    lines = [f"🏢 <b>پروفایل «{html_safe(biz.name)}»</b>", "",
             f"👤 مالک: {html_safe(biz.owner_name)}",
             f"🏷 صنف: {html_safe(biz.category_label)}",
             f"📞 تماس: {html_safe(biz.phone)}",
             f"📍 آدرس: {html_safe(biz.address or '—')}",
             f"🌐 وب‌سایت: {html_safe(biz.website or '—')}",
             f"📷 اینستاگرام: {html_safe(biz.instagram or '—')}",
             f"📌 وضعیت: {t('status_' + biz.status.value)}"]
    rows = [[InlineKeyboardButton(text=label, callback_data=cd("bprof_edit", bid, key))]
            for key, label in PROFILE_FIELDS]
    rows.append([InlineKeyboardButton(text="🖼 افزودن تصویر گالری", callback_data=cd("bprof_gal", bid))])
    imgs = await BusinessRepository(session).images(bid)
    if imgs:
        rows.append([InlineKeyboardButton(text=f"🗓 مدیریت گالری ({fa_num(len(imgs))})",
                                          callback_data=cd("bprof_gal_list", bid))])
    rows.append([InlineKeyboardButton(text=t("btn_back"), callback_data=cd("bm", bid))])
    await show(callback, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bprof_edit",))
async def profile_edit_field_cb(callback: CallbackQuery, state: FSMContext, **data):
    args = args_of(callback.data)
    bid, field = int(args[1]), str(args[2])
    await state.update_data(profile_business_id=bid, profile_field=field)
    await state.set_state(ProfileEdit.field)
    await show(callback, f"مقدار جدید برای «{next(label for k, label in PROFILE_FIELDS if k == field)}» را ارسال کنید:")


@router.message(StateFilter(ProfileEdit.field))
async def profile_edit_value(message: Message, session, user, state: FSMContext, **data):
    fsm = await state.get_data()
    if not fsm.get("profile_business_id"):
        return
    biz = await active_business(session, user, state, business_id=int(fsm["profile_business_id"]))
    try:
        await BusinessService(session, user).update_profile(biz.id, {fsm["profile_field"]: (message.text or "").strip()})
    except DomainError as exc:
        await message.answer(exc.user_message)
        return
    await state.clear()
    await profile_menu_cb(message, session, user, state, **data)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bprof_gal",))
async def gallery_add_cb(callback: CallbackQuery, state: FSMContext, **data):
    bid = int(args_of(callback.data)[1])
    await state.update_data(gallery_business_id=bid)
    await state.set_state(ProfileEdit.gallery_photo)
    await show(callback, "تصویری را برای گالری ارسال کنید:")
    from app.keyboards.reply import cancel_keyboard
    await callback.message.answer("تصویر گالری:", reply_markup=cancel_keyboard())


@router.message(StateFilter(ProfileEdit.gallery_photo))
async def gallery_add_input(message: Message, session, user, state: FSMContext, **data):
    fsm = await state.get_data()
    bid = fsm.get("gallery_business_id")
    if not bid or not message.photo:
        await message.answer("لطفاً یک تصویر ارسال کنید.")
        return
    await BusinessService(session, user).add_image(int(bid), message.photo[-1].file_id)
    await state.clear()
    await message.answer("✅ تصویر به گالری اضافه شد.")


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bprof_gal_list",))
async def gallery_list_cb(callback: CallbackQuery, session, **data):
    bid = int(args_of(callback.data)[1])
    imgs = await BusinessRepository(session).images(bid)
    rows = [[InlineKeyboardButton(text=f"🗑 حذف تصویر {fa_num(i)}", callback_data=cd("bprof_gal_del", bid, img.id))]
            for i, img in enumerate(imgs, 1)]
    rows.append([InlineKeyboardButton(text=t("btn_back"), callback_data=cd("bprof", bid))])
    await show(callback, "مدیریت گالری", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bprof_gal_del",))
async def gallery_delete_cb(callback: CallbackQuery, session, user, **data):
    args = args_of(callback.data)
    await BusinessService(session, user).remove_image(int(args[1]), int(args[2]))
    await gallery_list_cb(callback, session, **data)


async def _link_view(event, session, user, state: FSMContext, bid: int):
    biz = await active_business(session, user, state, business_id=bid)
    svc = BusinessService(session, user)
    link = await svc.ensure_public_link(biz)
    url = svc.deep_link(link.token)
    stats = await BusinessRepository(session).link_stats(biz.id, link.id)
    text = t("link_active", link=url, visits=fa_num(stats["visits"]),
             unique=fa_num(stats["unique"]), bookings=fa_num(stats["bookings"]))
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t("btn_copy_link"), callback_data=cd("blink_copy", bid))],
        [InlineKeyboardButton(text=t("btn_share_link"), url=f"https://t.me/share/url?url={url}&text={biz.name}")],
        [InlineKeyboardButton(text=t("btn_download_qr"), callback_data=cd("blink_dl", bid))],
        [InlineKeyboardButton(text=t("btn_regenerate_link"), callback_data=cd("blink_reg_ask", bid))],
        [InlineKeyboardButton(text=t("btn_link_stats"), callback_data=cd("blink_stats", bid))],
        [InlineKeyboardButton(text=t("btn_back"), callback_data=cd("bm", bid))],
    ])
    qr = await svc.qr_png(biz, link=link)
    if isinstance(event, CallbackQuery):
        await show(event, text, kb)
        await event.message.answer_photo(
            BufferedInputFile(qr, filename=f"qr_{biz.public_id}.png"),
            caption=t("qr_caption", name=biz.name),
        )
    else:
        await event.answer(text, reply_markup=kb)
        await event.answer_photo(BufferedInputFile(qr, filename=f"qr_{biz.public_id}.png"),
                                 caption=t("qr_caption", name=biz.name))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("blink",))
async def link_menu_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    await _link_view(callback, session, user, state, int(args_of(callback.data)[1]))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("blink_dl",))
async def link_download_cb(callback: CallbackQuery, session, user, **data):
    bid = int(args_of(callback.data)[1])
    biz = await active_business(session, user, business_id=bid)
    qr = await BusinessService(session, user).qr_png(biz)
    await callback.message.answer_document(
        BufferedInputFile(qr, filename=f"qr_{biz.public_id}.png"),
        caption=t("qr_caption", name=biz.name),
    )
    await callback.answer()


@router.callback_query(lambda c: args_of(c.data)[:1] == ("blink_copy",))
async def link_copy_cb(callback: CallbackQuery, session, user, **data):
    bid = int(args_of(callback.data)[1])
    await active_business(session, user, business_id=bid)
    url = BusinessService(session, user).deep_link((await BusinessRepository(session).active_link(bid)).token)
    await callback.answer(url, show_alert=True)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("blink_reg_ask",))
async def link_regen_ask_cb(callback: CallbackQuery, **data):
    bid = int(args_of(callback.data)[1])
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ لینک قبلی هم فعلاً معتبر بماند", callback_data=cd("blink_reg", bid, 0))],
        [InlineKeyboardButton(text="❌ لینک قبلی غیرفعال شود", callback_data=cd("blink_reg", bid, 1))],
        [InlineKeyboardButton(text=t("btn_cancel"), callback_data=cd("blink", bid))],
    ])
    await show(callback, "تولید لینک جدید:\n\nپیش‌فرض حفظ لینک‌های قبلی است تا QRهای چاپ‌شده خراب نشوند.", kb)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("blink_reg",))
async def link_regen_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    bid, deactivate = int(args[1]), bool(args[2])
    await active_business(session, user, state, business_id=bid)
    await BusinessService(session, user).regenerate_link(bid, deactivate_old=deactivate)
    await _link_view(callback, session, user, state, bid)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("blink_stats",))
async def link_stats_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    bid = int(args_of(callback.data)[1])
    biz = await active_business(session, user, state, business_id=bid)
    links = await BusinessRepository(session).links(bid)
    lines = [f"📊 آمار لینک‌های «{html_safe(biz.name)}»", ""]
    for link in links:
        st = await BusinessRepository(session).link_stats(bid, link.id)
        lines.append(f"• <code>{link.token}</code> ({'فعال' if link.is_active else 'غیرفعال'}): "
                     f"{fa_num(st['visits'])} ورود، {fa_num(st['unique'])} کاربر یکتا، "
                     f"{fa_num(st['bookings'])} رزرو از طریق لینک")
    await show(callback, "\n".join(lines), back("blink", bid))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bset",))
async def booking_settings_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    bid = int(args_of(callback.data)[1])
    biz = await active_business(session, user, state, business_id=bid)
    settings = await BusinessRepository(session).settings(bid)
    lines = [f"⚙️ <b>تنظیمات رزرو «{html_safe(biz.name)}»</b>", ""]
    rows = []
    for field, label in BOOL_SETTINGS:
        val = getattr(settings, field)
        lines.append(f"{'✅' if val else '❌'} {label}")
        rows.append([InlineKeyboardButton(text=f"{'✅' if val else '❌'} {label}",
                                          callback_data=cd("bset_tog", bid, field))])
    for field, label, *_ in INT_SETTINGS:
        lines.append(f"• {label}: {fa_num(getattr(settings, field))}")
        rows.append([InlineKeyboardButton(text=f"✏️ {label}", callback_data=cd("bset_num", bid, field))])
    rows.append([InlineKeyboardButton(text="⏰ یادآوری‌ها", callback_data=cd("bnotif", bid))])
    rows.append([InlineKeyboardButton(text=t("btn_back"), callback_data=cd("bm", bid))])
    await show(callback, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bset_tog",))
async def booking_setting_toggle_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    bid, field = int(args[1]), str(args[2])
    await active_business(session, user, state, business_id=bid)
    settings = await BusinessRepository(session).settings(bid)
    if field not in {f for f, _ in BOOL_SETTINGS}:
        await callback.answer(t("error_validation"), show_alert=True)
        return
    setattr(settings, field, not getattr(settings, field))
    await session.flush()
    await booking_settings_cb(callback, session, user, state, **data)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bset_num",))
async def booking_setting_num_cb(callback: CallbackQuery, state: FSMContext, **data):
    args = args_of(callback.data)
    bid, field = int(args[1]), str(args[2])
    await state.update_data(setting_business_id=bid, setting_field=field)
    await state.set_state(ProfileEdit.business_setting_value)
    await show(callback, f"مقدار عددی جدید برای «{next(label for f, label, *_ in INT_SETTINGS if f == field)}» ارسال کنید:")


@router.message(StateFilter(ProfileEdit.business_setting_value))
async def booking_setting_num_input(message: Message, session, user, state: FSMContext, **data):
    fsm = await state.get_data()
    if not fsm.get("setting_business_id"):
        return
    field = fsm["setting_field"]
    spec = next((s for s in INT_SETTINGS if s[0] == field), None)
    if not spec:
        await state.clear()
        return
    raw = (message.text or "").strip().translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
    if not raw.isdigit() or not spec[2] <= int(raw) <= spec[3]:
        await message.answer(f"عددی بین {spec[2]} و {spec[3]} وارد کنید:")
        return
    settings = await BusinessRepository(session).settings(int(fsm["setting_business_id"]))
    setattr(settings, field, int(raw))
    await session.flush()
    await state.clear()
    await message.answer("✅ تنظیمات ذخیره شد.")


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bnotif",))
async def notif_settings_biz_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    bid = int(args_of(callback.data)[1])
    biz = await active_business(session, user, state, business_id=bid)
    settings = await BusinessRepository(session).settings(bid)
    offsets = settings.reminder_offsets_minutes or []
    rows = [
        [InlineKeyboardButton(text=f"⏰ یادآوری مشتری: {'فعال (۲۴س، ۲س، ۳۰د)' if offsets else 'غیرفعال'}",
                              callback_data=cd("bnotif_tog", bid))],
        [InlineKeyboardButton(text=f"📅 گزارش روزانه: {'فعال' if settings.daily_digest_enabled else 'غیرفعال'}",
                              callback_data=cd("bnotif_dig", bid))],
        [InlineKeyboardButton(text=t("btn_back"), callback_data=cd("bset", bid))],
    ]
    await show(callback, f"🔔 تنظیمات اطلاع‌رسانی «{html_safe(biz.name)}»\n\n"
                         f"منطقه زمانی: {html_safe(settings.timezone)}\n"
                         f"یادآوری‌ها: {fa_num(len(offsets))} بازه",
               InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bnotif_tog",))
async def notif_tog_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    bid = int(args_of(callback.data)[1])
    await active_business(session, user, state, business_id=bid)
    settings = await BusinessRepository(session).settings(bid)
    global_settings = await SettingsService(session, user).get()
    settings.reminder_offsets_minutes = [] if settings.reminder_offsets_minutes else list(global_settings.default_reminder_offsets)
    await session.flush()
    await notif_settings_biz_cb(callback, session, user, state, **data)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bnotif_dig",))
async def notif_dig_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    bid = int(args_of(callback.data)[1])
    await active_business(session, user, state, business_id=bid)
    settings = await BusinessRepository(session).settings(bid)
    settings.daily_digest_enabled = not settings.daily_digest_enabled
    await session.flush()
    await notif_settings_biz_cb(callback, session, user, state, **data)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("brep",))
async def report_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    bid = int(args_of(callback.data)[1])
    biz = await active_business(session, user, state, business_id=bid)
    r = await ReportService(session, user).business_report(bid, period="month")
    svc_lines = [f"• {html_safe(name)}: {fa_num(cnt)}" for name, cnt in r["top_services"]] or ["—"]
    lines = [
        f"📈 <b>گزارش «{html_safe(biz.name)}»</b>", "",
        f"📅 امروز: {fa_num(r['today'])} | This month: {fa_num(r['period'])}".replace("This month", "این ماه"),
        f"👥 مشتریان جدید: {fa_num(r['new_customers'])} | وفادار: {fa_num(r['loyal_customers'])}",
        f"📉 نرخ لغو: {fa_num(r['cancel_rate'])}% | عدم مراجعه: {fa_num(r['no_show_rate'])}%",
        f"💰 رزروشده: {fa_num(r['booked_amount'])} تومان | تکمیل‌شده: {fa_num(r['completed_amount'])} تومان",
        f"🔗 ورود لینک: {fa_num(r['visits'])} ({fa_num(r['unique'])} یکتا) | رزرو از لینک: {fa_num(r['bookings'])}",
        "", "🏆 محبوب‌ترین خدمات:", *svc_lines,
    ]
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t("btn_export_csv"), callback_data=cd("brep_exp", bid, "csv", "bookings")),
         InlineKeyboardButton(text=t("btn_export_excel"), callback_data=cd("brep_exp", bid, "excel", "bookings"))],
        [InlineKeyboardButton(text="📄 خروجی مشتریان CSV", callback_data=cd("brep_exp", bid, "csv", "customers"))],
        [InlineKeyboardButton(text=t("btn_back"), callback_data=cd("bm", bid))],
    ])
    await show(callback, "\n".join(lines), kb)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("brep_exp",))
async def report_export_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    bid, fmt, kind = int(args[1]), str(args[2]), str(args[3])
    await active_business(session, user, state, business_id=bid)
    svc = ReportService(session, user)
    content, filename = (
        await svc.export_business_customers(bid, fmt=fmt) if kind == "customers"
        else await svc.export_business_bookings(bid, fmt=fmt)
    )
    await callback.message.answer_document(BufferedInputFile(content, filename=filename),
                                           caption="📊 فایل خروجی گزارش")
    await callback.answer()


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bbc",))
async def business_broadcast_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    bid = int(args_of(callback.data)[1])
    await active_business(session, user, state, business_id=bid)
    if not (await SettingsService(session, user).get()).business_broadcast_enabled:
        await callback.answer("ارسال پیام به مشتریان توسط مدیر سامانه فعال نشده است.", show_alert=True)
        return
    await state.update_data(business_broadcast_id=bid)
    await state.set_state(AdminFlow.broadcast_content)
    await show(callback, "متن اطلاع‌رسانی برای مشتریان کسب‌وکار خود را ارسال کنید:")
