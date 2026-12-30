"""Super Admin in-bot control panel: dashboard, tenants, users, bookings, settings, logs."""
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

from app.database.models.enums import (
    AppointmentStatus,
    BusinessStatus,
    ChangeSource,
    NotificationKind,
)
from app.handlers.helpers import appointment_detail_text, show
from app.keyboards.callback_data import args_of, cd
from app.keyboards.inline import admin_businesses, admin_menu, admin_user_detail, back
from app.localization import t
from app.repositories import (
    AppointmentRepository,
    BusinessRepository,
    SystemRepository,
    UserRepository,
)
from app.services import (
    AccessService,
    BookingService,
    BusinessService,
    NotificationService,
    ReportService,
    SettingsService,
    UserService,
)
from app.services.exceptions import DomainError
from app.states import AdminFlow
from app.utils.pagination import paginate
from app.utils.persian import fa_num, jalali_date, jalali_datetime
from app.utils.text import html_safe

router = Router(name="superadmin-panel")


@router.message(Command("admin"))
@router.callback_query(lambda c: args_of(c.data)[:1] == ("am",))
async def admin_home(event, is_super_admin: bool, **data):
    if not is_super_admin:
        await show(event, t("error_access"))
        return
    await show(event, t("admin_menu"), admin_menu())


@router.message(Command("stats"))
@router.callback_query(lambda c: args_of(c.data)[:1] == ("adash",))
async def dashboard_cb(event, session, user, **data):
    args = args_of(event.data) if isinstance(event, CallbackQuery) else ()
    period = str(args[1]) if len(args) > 1 else "today"
    d = await ReportService(session, user).dashboard()
    top = "\n".join(f"• {html_safe(name)}: {fa_num(cnt)}" for name, cnt in d["by_business"][:5]) or "—"
    text = t("admin_dashboard", **{k: fa_num(v) for k, v in d.items() if isinstance(v, (int, float))})
    text += f"\n\n🏆 رزرو به تفکیک کسب‌وکار:\n{top}"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=label, callback_data=cd("adash", key))
         for key, label in [("today", "امروز"), ("week", "هفته"), ("month", "ماه"), ("all", "همه")]],
        [InlineKeyboardButton(text="📈 آمار تفصیلی", callback_data=cd("astat", period))],
        [InlineKeyboardButton(text=t("btn_back"), callback_data=cd("am"))],
    ])
    await show(event, text, kb)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("astat",))
async def detailed_stats_cb(callback: CallbackQuery, session, user, **data):
    period = str(args_of(callback.data)[1])
    r = await ReportService(session, user).admin_report(period=period)
    lines = [
        f"📈 <b>گزارش کل سامانه ({period})</b>", "",
        f"👥 کاربران: {fa_num(r['users'])} ({fa_num(r['new_users'])} جدید)",
        f"🏢 کسب‌وکارها: {fa_num(r['businesses'])} ({fa_num(r['new_businesses'])} جدید، "
        f"{fa_num(r['active_businesses'])} فعال)",
        f"📅 رزروها: {fa_num(r['appointments'])} ({fa_num(r['period_appointments'])} در بازه)",
        f"✔️ تکمیل‌شده: {fa_num(r['completed'])} | لغو: {fa_num(r['cancel_rate'])}% | عدم مراجعه: {fa_num(r['no_show_rate'])}%",
        "", "🏷 به تفکیک صنف:", *(f"• {html_safe(k)}: {fa_num(v)}" for k, v in r["by_category"]),
        "", "🏙 به تفکیک شهر:", *(f"• {html_safe(k)}: {fa_num(v)}" for k, v in r["by_city"]),
        "", "🛎 محبوب‌ترین خدمات:", *(f"• {html_safe(k)}: {fa_num(v)}" for k, v in r["top_services"][:5]),
    ]
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=label, callback_data=cd("astat", key))
         for key, label in [("day", "روزانه"), ("week", "هفتگی"), ("month", "ماهانه"), ("all", "کل")]],
        [InlineKeyboardButton(text="📄 CSV", callback_data=cd("astat_exp", period, "csv")),
         InlineKeyboardButton(text="📊 Excel", callback_data=cd("astat_exp", period, "excel"))],
        [InlineKeyboardButton(text=t("btn_back"), callback_data=cd("am"))],
    ])
    await show(callback, "\n".join(lines), kb)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("astat_exp",))
async def stats_export_cb(callback: CallbackQuery, session, user, **data):
    args = args_of(callback.data)
    period, fmt = str(args[1]), str(args[2])
    rows = await AppointmentRepository(session).all_bookings(limit=100000)
    biz_names = {b.id: b.name for b in await BusinessRepository(session).list(limit=100000)}
    data_rows = [{"کسب‌وکار": biz_names.get(a.business_id, "—"), "خدمت": a.service_title_snapshot,
                  "تاریخ": jalali_date(a.start_at.date()), "وضعیت": a.status.value,
                  "مشتری": a.customer_name, "مبلغ": a.price_snapshot or ""} for a in rows]
    content, filename = await ReportService._export(data_rows, f"platform_{period}", fmt)
    await callback.message.answer_document(BufferedInputFile(content, filename=filename))
    await callback.answer()


# ---- Businesses ----

@router.message(Command("businesses"))
@router.callback_query(lambda c: args_of(c.data)[:1] == ("abiz",))
async def admin_businesses_cb(event, session, user, state: FSMContext, **data):
    args = args_of(event.data) if isinstance(event, CallbackQuery) else ()
    status_key = str(args[1]) if len(args) > 1 else "all"
    page = int(args[2]) if len(args) > 2 else 1
    status = None if status_key in ("all", "free") else BusinessStatus(status_key)
    fsm = await state.get_data()
    query = fsm.get("admin_business_search")
    biz_list = await BusinessRepository(session).list(status=status, query=query, limit=1000)
    pg = paginate(biz_list, page, per_page=8)
    await show(event, f"🏢 <b>مدیریت کسب‌وکارها</b>\nتعداد: {fa_num(len(biz_list))}",
               admin_businesses(pg.items, pg, status_key))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("abiz_det",))
async def admin_business_detail_cb(callback: CallbackQuery, session, user, **data):
    bid = int(args_of(callback.data)[1])
    biz = await BusinessRepository(session).get(bid, include_deleted=True)
    if not biz:
        await callback.answer(t("no_businesses"), show_alert=True)
        return
    summary = await BusinessService(session, user).profile_summary(bid)
    owner = await UserRepository(session).by_id(biz.owner_user_id)
    link = await BusinessRepository(session).active_link(bid)
    url = BusinessService(session, user).deep_link(link.token) if link else "—"
    text = (
        f"🏢 <b>{html_safe(biz.name)}</b> (#{fa_num(biz.id)})\n"
        f"🔑 شناسه عمومی: <code>{biz.public_id}</code>\n"
        f"👤 مالک: {html_safe(biz.owner_name)} (تلگرام: {owner.telegram_id if owner else '—'})\n"
        f"📞 تماس: {html_safe(biz.phone)}\n"
        f"🏷 صنف: {html_safe(biz.category_label)}\n"
        f"🏙 شهر: {html_safe(biz.city or '—')}\n"
        f"📍 آدرس: {html_safe(biz.address or '—')}\n"
        f"📅 ثبت: {jalali_datetime(biz.created_at)}\n"
        f"📌 وضعیت: {t('status_' + biz.status.value)}\n"
        f"👥 مشتریان: {fa_num(summary['customers'])} | 🛎 خدمات: {fa_num(summary['services'])} | "
        f"📅 رزروها: {fa_num(summary['appointments'])}\n"
        f"⭐ امتیاز: {fa_num(summary['rating'])} ({fa_num(summary['reviews'])} نظر)\n"
        f"🔗 لینک: {url}\n"
        f"📊 ورود: {fa_num(summary['visits'])} ({fa_num(summary['unique'])} یکتا)\n"
        + (f"📝 یادداشت مدیر: {html_safe(biz.admin_note)}\n" if biz.admin_note else "")
    )
    from app.keyboards.inline import admin_business_detail
    await show(callback, text, admin_business_detail(biz))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("abiz_st",))
async def admin_business_status_cb(callback: CallbackQuery, session, user, **data):
    args = args_of(callback.data)
    bid, status = int(args[1]), BusinessStatus(str(args[2]))
    await BusinessService(session, user).set_status(bid, status, reason=status.value)
    await admin_business_detail_cb(callback, session, user, **data)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("abiz_del",))
async def admin_business_delete_cb(callback: CallbackQuery, session, user, **data):
    bid = int(args_of(callback.data)[1])
    await BusinessService(session, user).soft_delete(bid)
    await callback.answer("کسب‌وکار به صورت منطقی حذف شد؛ سوابق حفظ شدند.", show_alert=True)
    await admin_business_detail_cb(callback, session, user, **data)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("abiz_note",))
async def admin_business_note_cb(callback: CallbackQuery, state: FSMContext, **data):
    await state.update_data(admin_note_business_id=int(args_of(callback.data)[1]))
    await state.set_state(AdminFlow.note)
    await show(callback, "یادداشت مدیریتی یا دلیل تصمیم را وارد کنید:")


@router.message(StateFilter(AdminFlow.note))
async def admin_note_input(message: Message, session, user, state: FSMContext, **data):
    fsm = await state.get_data()
    bid = fsm.get("admin_note_business_id")
    if not bid:
        return
    biz = await BusinessRepository(session).get(int(bid))
    if biz:
        biz.admin_note = (message.text or "").strip()[:2000]
        await SystemRepository(session).audit(
            actor_user_id=user.id, actor_telegram_id=user.telegram_id,
            action="business.admin_note", entity_type="business", entity_id=biz.id,
            business_id=biz.id, details={"note": biz.admin_note},
        )
    await state.clear()
    await message.answer("✅ یادداشت ذخیره شد.")


@router.callback_query(lambda c: args_of(c.data)[:1] == ("abiz_link",))
async def admin_business_link_cb(callback: CallbackQuery, session, user, **data):
    bid = int(args_of(callback.data)[1])
    link = await BusinessService(session, user).regenerate_link(bid, deactivate_old=False)
    await callback.answer(f"لینک جدید: {BusinessService(session, user).deep_link(link.token)}", show_alert=True)


# ---- Users ----

@router.message(Command("users"))
@router.callback_query(lambda c: args_of(c.data)[:1] == ("ausr",))
async def admin_users_cb(event, session, user, state: FSMContext, **data):
    args = args_of(event.data) if isinstance(event, CallbackQuery) else ()
    page = int(args[1]) if len(args) > 1 else 1
    fsm = await state.get_data()
    users = await UserRepository(session).search(query=fsm.get("admin_user_search"), limit=1000)
    pg = paginate(users, page, per_page=8)
    kb_rows = [[InlineKeyboardButton(text=f"#{u.id} {u.full_name} ({u.telegram_id})",
                                     callback_data=cd("ausr_det", u.id))] for u in pg.items]
    if pg.page > 1:
        kb_rows.append([InlineKeyboardButton(text=t("btn_prev_page"), callback_data=cd("ausr", pg.page - 1))])
    if pg.page < pg.total_pages:
        kb_rows.append([InlineKeyboardButton(text=t("btn_next_page"), callback_data=cd("ausr", pg.page + 1))])
    kb_rows.append([InlineKeyboardButton(text="🔎 جست‌وجو", callback_data=cd("ausr_search")),
                    InlineKeyboardButton(text="👥 مشتریان یکپارچه", callback_data=cd("auniq", 1))])
    kb_rows.append([InlineKeyboardButton(text=t("btn_back"), callback_data=cd("am"))])
    await show(event, f"👥 <b>کاربران سامانه</b>\nتعداد: {fa_num(len(users))}",
               InlineKeyboardMarkup(inline_keyboard=kb_rows))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("ausr_search",))
async def admin_user_search_cb(callback: CallbackQuery, state: FSMContext, **data):
    await state.set_state(AdminFlow.admin_search)
    await show(callback, "شناسه تلگرام، نام، نام کاربری یا شماره موبایل را جست‌وجو کنید:")


@router.message(StateFilter(AdminFlow.admin_search))
async def admin_search_dispatch(message: Message, session, user, state: FSMContext, **data):
    fsm = await state.get_data()
    text = (message.text or "").strip()
    if fsm.get("admin_cat_add"):
        try:
            await BusinessService(session, user).create_category(text)
        except DomainError as exc:
            await message.answer(exc.user_message)
            return
        await state.clear()
        await message.answer("✅ صنف اضافه شد.")
        return
    if fsm.get("admin_biz_search_mode"):
        await state.clear()
        await state.update_data(admin_business_search=text[:100])
        await message.answer("✅ جست‌وجو اعمال شد.")
        return
    await state.clear()
    await state.update_data(admin_user_search=text[:100])
    await message.answer("✅ جست‌وجو اعمال شد.")


@router.callback_query(lambda c: args_of(c.data)[:1] == ("ausr_det",))
async def admin_user_detail_cb(callback: CallbackQuery, session, user, **data):
    uid = int(args_of(callback.data)[1])
    target = await UserRepository(session).by_id(uid)
    if not target:
        await callback.answer(t("error_validation"), show_alert=True)
        return
    owned = await BusinessRepository(session).by_owner(target.id)
    appts = await AppointmentRepository(session).by_user(target.id, limit=1000)
    is_admin = await AccessService(session, user).is_super_admin(target)
    text = (f"👤 <b>{html_safe(target.full_name)}</b>\n"
            f"🆔 تلگرام: <code>{target.telegram_id}</code>\n"
            f"@Username: {html_safe(target.username or '—')}\n"
            f"📞 موبایل: {html_safe(target.phone or '—')}\n"
            f"🎭 نقش‌ها: {', '.join(r.value for r in target.role_set)}\n"
            f"🏢 کسب‌وکارها: {fa_num(len(owned))} | 📅 رزروها: {fa_num(len(appts))}\n"
            f"📅 عضویت: {jalali_datetime(target.created_at)}\n"
            f"🕘 آخرین فعالیت: {jalali_datetime(target.last_activity_at)}\n"
            f"📌 وضعیت: {'فعال' if target.is_active else 'مسدود'}")
    await show(callback, text, admin_user_detail(target, is_admin))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("ausr_blk",))
async def admin_user_block_cb(callback: CallbackQuery, session, user, **data):
    uid = int(args_of(callback.data)[1])
    target = await UserRepository(session).by_id(uid)
    await UserService(session, user).set_blocked(target.telegram_id, target.is_active)
    await admin_user_detail_cb(callback, session, user, **data)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("ausr_radm",))
async def admin_revoke_cb(callback: CallbackQuery, session, user, **data):
    tid = int(args_of(callback.data)[1])
    await UserService(session, user).revoke_admin(tid)
    await callback.answer("دسترسی مدیر لغو شد.", show_alert=True)
    await admin_home(callback, True, **data)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("ausr_msg",))
async def admin_user_msg_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    await state.update_data(admin_dm_user_id=int(args_of(callback.data)[1]))
    await state.set_state(AdminFlow.note)
    await show(callback, "پیام اختصاصی برای این کاربر ارسال کنید:")


@router.message(StateFilter(AdminFlow.note))
async def admin_dm_input(message: Message, session, user, state: FSMContext, **data):
    fsm = await state.get_data()
    uid = fsm.get("admin_dm_user_id")
    if not uid:
        return
    target = await UserRepository(session).by_id(int(uid))
    if target:
        await SystemRepository(session).enqueue_notification(
            user_id=target.id, kind=NotificationKind.SYSTEM_ALERT,
            text=f"📩 پیام از پشتیبانی سامانه:\n{(message.text or '')[:3500]}",
        )
    await state.clear()
    await message.answer("✅ پیام در صف ارسال قرار گرفت.")


@router.callback_query(lambda c: args_of(c.data)[:1] == ("auniq",))
async def unified_customers_cb(callback: CallbackQuery, session, user, **data):
    page = int(args_of(callback.data)[1])
    rows = await UserService(session, user).unified_customers(limit=1000)
    pg = paginate(rows, page, per_page=8)
    lines = [f"👥 <b>مشتریان یکپارچه تمام کسب‌وکارها</b> ({fa_num(len(rows))})", ""]
    lines += [f"• {html_safe(r['customer'])} ({html_safe(r['phone'])}) → "
              f"#{r['business_id']} | {html_safe(r['service'])} | {r['date']} | {r['status']}"
              for r in pg.items]
    kb_rows = []
    if pg.page > 1:
        kb_rows.append([InlineKeyboardButton(text=t("btn_prev_page"), callback_data=cd("auniq", pg.page - 1))])
    if pg.page < pg.total_pages:
        kb_rows.append([InlineKeyboardButton(text=t("btn_next_page"), callback_data=cd("auniq", pg.page + 1))])
    kb_rows.append([InlineKeyboardButton(text=t("btn_back"), callback_data=cd("ausr", 1))])
    await show(callback, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=kb_rows))


# ---- All bookings ----

@router.message(Command("allbookings"))
@router.callback_query(lambda c: args_of(c.data)[:1] == ("aall",))
async def all_bookings_cb(event, session, user, **data):
    args = args_of(event.data) if isinstance(event, CallbackQuery) else ()
    page = int(args[1]) if len(args) > 1 else 1
    rows = await AppointmentRepository(session).all_bookings(limit=1000)
    pg = paginate(rows, page, per_page=8)
    kb_rows = [[InlineKeyboardButton(
        text=f"{a.public_code} • {a.customer_name[:18]} • {jalali_date(a.start_at.date())}",
        callback_data=cd("aap", a.id))] for a in pg.items]
    if pg.page > 1:
        kb_rows.append([InlineKeyboardButton(text=t("btn_prev_page"), callback_data=cd("aall", pg.page - 1))])
    if pg.page < pg.total_pages:
        kb_rows.append([InlineKeyboardButton(text=t("btn_next_page"), callback_data=cd("aall", pg.page + 1))])
    kb_rows.append([InlineKeyboardButton(text="📄 CSV", callback_data=cd("aall_exp", "csv")),
                    InlineKeyboardButton(text="📊 Excel", callback_data=cd("aall_exp", "excel"))])
    kb_rows.append([InlineKeyboardButton(text=t("btn_back"), callback_data=cd("am"))])
    await show(event, f"📅 <b>تمام رزروهای سامانه</b> ({fa_num(len(rows))})",
               InlineKeyboardMarkup(inline_keyboard=kb_rows))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("aap",))
async def admin_appointment_cb(callback: CallbackQuery, session, user, is_super_admin: bool, **data):
    appt_id = int(args_of(callback.data)[1])
    appt = await BookingService(session, user).get(appt_id)
    text = await appointment_detail_text(session, appt, business_mode=True)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=label, callback_data=cd("aast", appt_id, status.value))
         for label, status in [("✅ تأیید", AppointmentStatus.CONFIRMED),
                               ("❌ رد", AppointmentStatus.REJECTED),
                               ("✔️ تکمیل", AppointmentStatus.COMPLETED)]],
        [InlineKeyboardButton(text=t("btn_back"), callback_data=cd("aall", 1))],
    ])
    await show(callback, text, kb)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("aast",))
async def admin_appointment_status_cb(callback: CallbackQuery, session, user, **data):
    args = args_of(callback.data)
    appt = await BookingService(session, user).change_status(
        int(args[1]), AppointmentStatus(str(args[2])), actor=user,
        source=ChangeSource.SUPER_ADMIN,
    )
    await callback.answer(f"وضعیت به {appt.status.value} تغییر یافت.", show_alert=True)
    await admin_appointment_cb(callback, session, user, True, **data)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("aall_exp",))
async def admin_bookings_export_cb(callback: CallbackQuery, session, user, **data):
    fmt = str(args_of(callback.data)[1])
    content, filename = await ReportService(session, user).export_admin_bookings(fmt=fmt)
    await callback.message.answer_document(BufferedInputFile(content, filename=filename))
    await callback.answer()


# ---- Categories ----

@router.callback_query(lambda c: args_of(c.data)[:1] == ("acat",))
async def admin_categories_cb(callback: CallbackQuery, session, **data):
    cats = await BusinessService(session).categories(active_only=False)
    rows = [[InlineKeyboardButton(
        text=f"{'✅' if c.is_active else '❌'} {c.icon} {c.name_fa}",
        callback_data=cd("acat_tog", c.id)),
        InlineKeyboardButton(text="🗑", callback_data=cd("acat_del", c.id))] for c in cats]
    rows.append([InlineKeyboardButton(text="➕ افزودن صنف", callback_data=cd("acat_add"))])
    rows.append([InlineKeyboardButton(text=t("btn_back"), callback_data=cd("am"))])
    await show(callback, "🗂 <b>مدیریت صنف‌ها</b>", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("acat_add",))
async def admin_cat_add_cb(callback: CallbackQuery, state: FSMContext, **data):
    await state.update_data(admin_cat_add=True, admin_biz_search_mode=False)
    await state.set_state(AdminFlow.admin_search)
    await show(callback, "نام صنف جدید را وارد کنید:")


@router.callback_query(lambda c: args_of(c.data)[:1] == ("acat_tog",))
async def admin_cat_toggle_cb(callback: CallbackQuery, session, user, **data):
    cid = int(args_of(callback.data)[1])
    cat = await BusinessRepository(session).category(cid)
    if cat:
        await BusinessService(session, user).set_category_active(cid, not cat.is_active)
    await admin_categories_cb(callback, session, **data)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("acat_del",))
async def admin_cat_delete_cb(callback: CallbackQuery, session, user, **data):
    await BusinessService(session, user).delete_category(int(args_of(callback.data)[1]))
    await admin_categories_cb(callback, session, **data)


# ---- Access management ----

@router.callback_query(lambda c: args_of(c.data)[:1] == ("aacc",))
async def access_menu_cb(callback: CallbackQuery, session, user, **data):
    admins = await UserRepository(session).admins()
    rows = [[InlineKeyboardButton(text=f"🛡 {a.full_name} ({a.telegram_id})",
                                  callback_data=cd("ausr_det", a.id))] for a in admins]
    rows.append([InlineKeyboardButton(text="➕ اعطای دسترسی با شناسه عددی تلگرام", callback_data=cd("aacc_grant"))])
    rows.append([InlineKeyboardButton(text=t("btn_back"), callback_data=cd("am"))])
    await show(callback, "🛡 <b>مدیریت دسترسی‌ها</b>\n\nفقط شناسه عددی Telegram User ID معتبر است.",
               InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("aacc_grant",))
async def access_grant_cb(callback: CallbackQuery, state: FSMContext, **data):
    await state.set_state(AdminFlow.grant_admin_id)
    await show(callback, "شناسه عددی Telegram UserID Management را وارد کنید:")


@router.message(StateFilter(AdminFlow.grant_admin_id))
async def access_grant_input(message: Message, session, user, state: FSMContext, **data):
    raw = (message.text or "").strip()
    if not raw.isdigit() or int(raw) <= 0:
        await message.answer("فقط شناسه عددی-positive تلگرام معتبر است. دوباره وارد کنید:")
        return
    try:
        await UserService(session, user).grant_admin(int(raw))
    except DomainError as exc:
        await message.answer(exc.user_message)
        return
    await state.clear()
    await message.answer("✅ دسترسی مدیرکل اعطا شد.")


# ---- Global settings ----

TOGGLE_SETTINGS = [
    ("allow_new_businesses", "ثبت کسب‌وکار جدید"),
    ("require_business_approval", "نیاز به تأیید کسب‌وکار"),
    ("require_booking_approval", "نیاز به تأیید رزرو"),
    ("maintenance_mode", "حالت تعمیر و نگهداری"),
    ("support_enabled", "پشتیبانی"),
    ("reviews_enabled", "نظرات"),
    ("broadcast_enabled", "پیام همگانی"),
    ("business_broadcast_enabled", "پیام صاحبان کسب‌وکار به مشتریان"),
]
TEXT_SETTINGS = [
    ("system_name", "نام سامانه"), ("welcome_text", "متن خوش‌آمدگویی"),
    ("rules_text", "قوانین"), ("privacy_text", "حریم خصوصی"), ("help_text", "راهنما"),
]
INT_SETTINGS = [
    ("max_businesses_per_user", "حداکثر کسب‌وکار هر کاربر"),
    ("max_active_bookings_per_customer", "حداکثر رزرو فعال هر مشتری"),
]


@router.message(Command("settings"))
@router.callback_query(lambda c: args_of(c.data)[:1] == ("aset",))
async def global_settings_cb(event, session, **data):
    s = await SystemRepository(session).settings()
    lines = ["⚙️ <b>تنظیمات عمومی سامانه</b>", ""]
    rows = []
    for field, label in TOGGLE_SETTINGS:
        val = getattr(s, field)
        lines.append(f"{'✅' if val else '❌'} {label}")
        rows.append([InlineKeyboardButton(text=f"{'✅' if val else '❌'} {label}",
                                          callback_data=cd("aset_tog", field))])
    for field, label in TEXT_SETTINGS:
        rows.append([InlineKeyboardButton(text=f"✏️ {label}", callback_data=cd("aset_txt", field))])
    for field, label in INT_SETTINGS:
        lines.append(f"• {label}: {fa_num(getattr(s, field))}")
        rows.append([InlineKeyboardButton(text=f"✏️ {label}", callback_data=cd("aset_num", field))])
    rows.append([InlineKeyboardButton(text=t("btn_back"), callback_data=cd("am"))])
    await show(event, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("aset_tog",))
async def global_setting_toggle_cb(callback: CallbackQuery, session, user, **data):
    field = str(args_of(callback.data)[1])
    s = await SettingsService(session, user).get()
    await SettingsService(session, user).update(field, not getattr(s, field))
    await global_settings_cb(callback, session, **data)


@router.callback_query(lambda c: args_of(c.data)[:1] in (("aset_txt",), ("aset_num",)))
async def global_setting_edit_cb(callback: CallbackQuery, state: FSMContext, **data):
    args = args_of(callback.data)
    await state.update_data(global_setting_field=str(args[1]), global_setting_kind=str(args[0]))
    await state.set_state(AdminFlow.setting_value)
    await show(callback, f"مقدار جدید برای «{args[1]}» ارسال کنید:")


@router.message(StateFilter(AdminFlow.setting_value))
async def global_setting_input(message: Message, session, user, state: FSMContext, **data):
    fsm = await state.get_data()
    field = fsm.get("global_setting_field")
    if not field:
        return
    kind = fsm.get("global_setting_kind")
    value = (message.text or "").strip()
    if kind == "aset_num":
        clean = value.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
        if not clean.isdigit():
            await message.answer("عدد معتبر وارد کنید:")
            return
        value = int(clean)
    try:
        await SettingsService(session, user).update(field, value)
    except DomainError as exc:
        await message.answer(exc.user_message)
        return
    await state.clear()
    await message.answer("✅ تنظیمات ذخیره شد.")


# ---- Notifications & logs ----

@router.callback_query(lambda c: args_of(c.data)[:1] == ("anot",))
async def notifications_info_cb(callback: CallbackQuery, session, **data):
    from sqlalchemy import func, select

    from app.database.models import Notification
    rows = list((await session.execute(
        select(Notification.status, func.count(Notification.id)).group_by(Notification.status)
    )).all())
    text = "🔔 <b>صف اطلاع‌رسانی‌ها</b>\n\n" + ("\n".join(
        f"• {st.value}: {fa_num(cnt)}" for st, cnt in rows
    ) if rows else "پیامی در صف نیست.")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📤 ارسال پیام‌های در صف", callback_data=cd("anot_flush"))],
        [InlineKeyboardButton(text=t("btn_back"), callback_data=cd("am"))],
    ])
    await show(callback, text, kb)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("anot_flush",))
async def notifications_flush_cb(callback: CallbackQuery, session, bot, **data):
    stats = await NotificationService(session, bot).flush_notifications()
    await show(callback, f"✅ ارسال شد: {fa_num(stats['sent'])} | ناموفق: {fa_num(stats['failed'])} | "
                         f"ردشده: {fa_num(stats['skipped'])}", back("anot"))


@router.message(Command("logs"))
@router.callback_query(lambda c: args_of(c.data)[:1] == ("alog",))
async def logs_cb(event, session, **data):
    args = args_of(event.data) if isinstance(event, CallbackQuery) else ()
    kind = str(args[1]) if len(args) > 1 else "errors"
    sys_repo = SystemRepository(session)
    if kind == "errors":
        items = await sys_repo.system_logs(limit=50)
        lines = [f"📝 <b>گزارش خطاها</b> ({fa_num(len(items))})", ""] + [
            f"• {html_safe(x.level)} | {html_safe(x.module)} | {jalali_datetime(x.created_at)}\n"
            f"  {html_safe(x.message[:180])}" for x in items[:12]
        ]
        if not items:
            lines.append(t("logs_empty"))
    else:
        items = await sys_repo.audit_logs(limit=50)
        lines = [f"🕘 <b>گزارش حسابرسی (Audit Log)</b> ({fa_num(len(items))})", ""] + [
            f"• {html_safe(x.action)} | {html_safe(x.entity_type)}#{html_safe(x.entity_id or '-')} | "
            f"{jalali_datetime(x.created_at)}" for x in items[:15]
        ]
        if not items:
            lines.append("ثبتی وجود ندارد.")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔴 خطاها", callback_data=cd("alog", "errors", 1)),
         InlineKeyboardButton(text="🕘 حسابرسی", callback_data=cd("alog", "audit", 1))],
        [InlineKeyboardButton(text=t("btn_back"), callback_data=cd("am"))],
    ])
    await show(event, "\n".join(lines), kb)
