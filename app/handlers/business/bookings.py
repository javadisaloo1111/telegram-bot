"""Booking management, status transitions, manual bookings and per-tenant customer CRM."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from aiogram import Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.database.base import utcnow
from app.database.models.enums import AppointmentStatus, ChangeSource
from app.handlers.helpers import active_business, appointment_detail_text, show
from app.keyboards.callback_data import args_of, cd
from app.keyboards.inline import appointment_actions, back
from app.localization import t
from app.repositories import AppointmentRepository, BusinessRepository
from app.services import AccessService, BookingService
from app.services.exceptions import DomainError
from app.states import AdminFlow, AppointmentFlow
from app.utils.pagination import paginate
from app.utils.persian import fa_num, format_time, jalali_date, to_local
from app.utils.phone import normalize_mobile
from app.utils.text import html_safe

router = Router(name="business-bookings")

FILTERS = [
    ("all", "همه"), ("today", "امروز"), ("tomorrow", "فردا"),
    ("week", "این هفته"), ("upcoming", "آینده"), ("past", "گذشته"),
    ("pending", "جدید"), ("confirmed", "تأییدشده"), ("completed", "تکمیل‌شده"),
    ("cancelled", "لغوشده"), ("no_show", "عدم مراجعه"),
]


def _filter_window(key: str) -> tuple[datetime | None, datetime | None, AppointmentStatus | None]:
    now = utcnow()
    if key == "today":
        s = now.replace(hour=0, minute=0, second=0, microsecond=0)
        return s, s + timedelta(days=1), None
    if key == "tomorrow":
        s = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        return s, s + timedelta(days=1), None
    if key == "week":
        return now, now + timedelta(days=7), None
    if key == "upcoming":
        return now, None, None
    if key == "past":
        return None, now, None
    if key == "pending":
        return None, None, AppointmentStatus.PENDING
    if key == "confirmed":
        return None, None, AppointmentStatus.CONFIRMED
    if key == "completed":
        return None, None, AppointmentStatus.COMPLETED
    if key == "cancelled":
        return None, None, None  # handled specially
    if key == "no_show":
        return None, None, AppointmentStatus.NO_SHOW
    return None, None, None


@router.message(Command("bookings"))
@router.callback_query(lambda c: args_of(c.data)[:1] == ("bbook",))
async def bookings_list(event, session, user, state: FSMContext, **data):
    args = args_of(event.data) if isinstance(event, CallbackQuery) else ()
    bid = int(args[1]) if len(args) > 1 else None
    key = str(args[2]) if len(args) > 2 else "all"
    page = int(args[3]) if len(args) > 3 else 1
    biz = await active_business(session, user, state, business_id=bid)
    fsm = await state.get_data()
    query = fsm.get("booking_search")
    start, end, status = _filter_window(key)
    rows = await AppointmentRepository(session).by_business(
        biz.id, start=start, end=end, statuses=[status] if status else None,
        query=query, limit=1000,
    )
    if key == "cancelled":
        rows = [a for a in rows if "cancelled" in a.status.value or a.status == AppointmentStatus.REJECTED]
    pg = paginate(rows, page, per_page=8)
    lines = [f"📅 <b>رزروهای «{html_safe(biz.name)}»</b>",
             f"فیلتر: {dict(FILTERS).get(key, key)} | تعداد: {fa_num(len(rows))}"]
    if query:
        lines.append(f"🔎 جست‌وجو: {html_safe(query)}")
    kb_rows = []
    for appt in pg.items:
        local = to_local(appt.start_at, (await BusinessRepository(session).settings(biz.id)).timezone)
        kb_rows.append([InlineKeyboardButton(
            text=f"{appt.public_code} • {appt.customer_name[:20]} • {jalali_date(local.date())} {format_time(local)}",
            callback_data=cd("bap", appt.id))])
    if pg.page > 1:
        kb_rows.append([InlineKeyboardButton(text=t("btn_prev_page"), callback_data=cd("bbook", biz.id, key, pg.page - 1))])
    if pg.page < pg.total_pages:
        kb_rows.append([InlineKeyboardButton(text=t("btn_next_page"), callback_data=cd("bbook", biz.id, key, pg.page + 1))])
    filter_row = [InlineKeyboardButton(text=label, callback_data=cd("bbook", biz.id, k, 1))
                  for k, label in FILTERS[:6]]
    filter_row2 = [InlineKeyboardButton(text=label, callback_data=cd("bbook", biz.id, k, 1))
                   for k, label in FILTERS[6:]]
    kb_rows.append(filter_row)
    kb_rows.append(filter_row2)
    kb_rows.append([InlineKeyboardButton(text="🔎 جست‌وجو", callback_data=cd("bsearch", biz.id)),
                    InlineKeyboardButton(text="➕ رزرو دستی", callback_data=cd("bmanual", biz.id)),
                    InlineKeyboardButton(text=t("btn_export_csv"), callback_data=cd("bbookexp", biz.id))])
    kb_rows.append([InlineKeyboardButton(text=t("btn_back"), callback_data=cd("bm", biz.id))])
    await show(event, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=kb_rows))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bsearch",))
async def booking_search_cb(callback: CallbackQuery, state: FSMContext, **data):
    await state.update_data(search_business_id=int(args_of(callback.data)[1]))
    await state.set_state(AdminFlow.booking_search)
    await show(callback, "نام، شماره موبایل، کد پیگیری یا نام خدمت را جست‌وجو کنید:")


@router.message(StateFilter(AdminFlow.booking_search))
async def booking_search_input(message: Message, session, user, state: FSMContext, **data):
    fsm = await state.get_data()
    bid = fsm.get("search_business_id")
    if not bid:
        return
    await state.update_data(booking_search=(message.text or "").strip()[:100])
    await state.set_state(None)
    await bookings_list(message, session, user, state, **data)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bbookexp",))
async def booking_export_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    from aiogram.types import BufferedInputFile

    from app.services import ReportService
    bid = int(args_of(callback.data)[1])
    await active_business(session, user, state, business_id=bid)
    content, filename = await ReportService(session, user).export_business_bookings(bid, fmt="csv")
    await callback.message.answer_document(BufferedInputFile(content, filename=filename))
    await callback.answer()


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bap",))
async def booking_detail_cb(callback: CallbackQuery, session, user, is_super_admin: bool, **data):
    appt_id = int(args_of(callback.data)[1])
    appt = await AccessService(session, user).require_appointment_access(appt_id, user)
    text = await appointment_detail_text(session, appt, business_mode=True)
    history = await AppointmentRepository(session).history(appt.id)
    if history:
        text += "\n\n📜 سابقه تغییرات:\n" + "\n".join(
            f"• {jalali_date(h.created_at.date())}: {h.old_status.value if h.old_status else '—'} → {h.new_status.value}"
            for h in history[-6:]
        )
    owner_mode = is_super_admin or bool(await AccessService(session, user).is_business_owner(appt.business_id, user))
    await show(callback, text, appointment_actions(appt, business_mode=owner_mode))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bast",))
async def booking_status_cb(callback: CallbackQuery, session, user, is_super_admin: bool, **data):
    args = args_of(callback.data)
    appt_id, new_status = int(args[1]), AppointmentStatus(str(args[2]))
    is_admin = await AccessService(session, user).is_super_admin(user)
    appt = await BookingService(session, user).change_status(
        appt_id, new_status, actor=user,
        source=ChangeSource.SUPER_ADMIN if is_admin else ChangeSource.BUSINESS,
    )
    await show(
        callback, f"✅ وضعیت رزرو {appt.public_code} به «{t('appt_' + new_status.value)}» تغییر یافت.",
        back("bap", appt_id),
    )


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bnote",))
async def booking_note_cb(callback: CallbackQuery, state: FSMContext, **data):
    await state.update_data(note_appointment_id=int(args_of(callback.data)[1]))
    await state.set_state(AppointmentFlow.note)
    await show(callback, "توضیحات داخلی را وارد کنید:")


@router.message(StateFilter(AppointmentFlow.note))
async def booking_note_input(message: Message, session, user, state: FSMContext, **data):
    appt_id = (await state.get_data()).get("note_appointment_id")
    if not appt_id:
        return
    await BookingService(session, user).add_note(int(appt_id), user, message.text or "", is_internal=True)
    await state.clear()
    await message.answer("✅ توضیحات ذخیره شد.")


# ---- Manual booking ----

@router.callback_query(lambda c: args_of(c.data)[:1] == ("bmanual",))
async def manual_booking_start_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    bid = int(args_of(callback.data)[1])
    biz = await active_business(session, user, state, business_id=bid)
    services = await BusinessRepository(session).services(bid)
    rows = [[InlineKeyboardButton(text=s.title, callback_data=cd("bman_svc", bid, s.id))] for s in services]
    rows.append([InlineKeyboardButton(text=t("btn_back"), callback_data=cd("bbook", bid, "all", 1))])
    await state.update_data(manual_business_id=bid)
    await show(callback, f"➕ رزرو دستی برای «{html_safe(biz.name)}» — خدمت را انتخاب کنید:",
               InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bman_svc",))
async def manual_service_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    bid, sid = int(args[1]), int(args[2])
    await active_business(session, user, state, business_id=bid)
    import jdatetime as jd

    from app.keyboards.calendar import jalali_calendar
    jt = jd.date.today()
    await state.update_data(manual_service_id=sid)
    await state.set_state(AppointmentFlow.manual_date)
    await show(callback, "تاریخ رزرو را از تقویم انتخاب کنید:",
               jalali_calendar(bid, jyear=jt.year, jmonth=jt.month, op="bman_day"))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bman_cal",))
async def manual_month_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    bid, jy, jm = int(args[1]), int(args[2]), int(args[3])
    await state.update_data(manual_business_id=bid)
    from app.keyboards.calendar import jalali_calendar
    await show(callback, f"تاریخ را انتخاب کنید ({jy}/{jm}):",
               jalali_calendar(bid, jyear=jy, jmonth=jm, op="bman_day"))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bman_day",))
async def manual_day_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    bid, day_iso = int(args[1]), str(args[2])
    await active_business(session, user, state, business_id=bid)
    fsm = await state.get_data()
    biz = await BusinessRepository(session).get(bid)
    service = await BusinessRepository(session).service(bid, int(fsm["manual_service_id"]))
    slots = await BookingService(session, user).schedule.generate_slots(biz, service, date.fromisoformat(day_iso))
    kb_rows = [
        [InlineKeyboardButton(text=format_time(to_local(s.start_at)),
                              callback_data=cd("bman_tm", bid, s.start_at.isoformat()))
         for s in slots[i: i + 3]]
        for i in range(0, len(slots[:24]), 3)
    ]
    kb_rows.append([InlineKeyboardButton(text=t("btn_cancel"), callback_data=cd("cxl"))])
    kb = InlineKeyboardMarkup(inline_keyboard=kb_rows)
    await state.update_data(manual_day=day_iso)
    await state.set_state(AppointmentFlow.manual_time)
    await show(callback, "ساعت خالی را انتخاب کنید:", kb)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bman_tm",))
async def manual_time_cb(callback: CallbackQuery, state: FSMContext, **data):
    args = args_of(callback.data)
    await state.update_data(manual_business_id=int(args[1]), manual_start_at=str(args[2]))
    await state.set_state(AppointmentFlow.manual_name)
    await show(callback, "نام و نام خانوادگی مشتری را وارد کنید:")


@router.message(StateFilter(AppointmentFlow.manual_name))
async def manual_name_input(message: Message, state: FSMContext, **data):
    if len((message.text or "").strip()) < 2:
        await message.answer("نام معتبر وارد کنید:")
        return
    await state.update_data(manual_name=message.text.strip())
    await state.set_state(AppointmentFlow.manual_phone)
    await message.answer(t("phone_prompt"))


@router.message(StateFilter(AppointmentFlow.manual_phone))
async def manual_phone_input(message: Message, session, user, state: FSMContext, **data):
    phone = normalize_mobile(message.text or "")
    if not phone:
        await message.answer(t("phone_invalid"))
        return
    fsm = await state.get_data()
    try:
        appt = await BookingService(session, user).create_booking(
            int(fsm["manual_business_id"]), service_id=int(fsm["manual_service_id"]),
            start_at=datetime.fromisoformat(fsm["manual_start_at"]),
            customer_name=fsm["manual_name"], phone=phone, actor=user, manual=True,
        )
    except DomainError as exc:
        await message.answer(exc.user_message)
        return
    await state.clear()
    await message.answer(f"✅ رزرو دستی ثبت شد.\n🔖 کد پیگیری: {appt.public_code}")


# ---- Customer CRM ----

@router.callback_query(lambda c: args_of(c.data)[:1] == ("bcust",))
async def customers_list_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    bid, page = int(args[1]), int(args[2]) if len(args) > 2 else 1
    biz = await active_business(session, user, state, business_id=bid)
    fsm = await state.get_data()
    profiles = await AppointmentRepository(session).profiles(bid, query=fsm.get("customer_search"), limit=1000)
    pg = paginate(profiles, page, per_page=8)
    rows = [[InlineKeyboardButton(text=f"{p.full_name} — {p.phone}", callback_data=cd("bcust_det", p.id))]
            for p in pg.items]
    if pg.page > 1:
        rows.append([InlineKeyboardButton(text=t("btn_prev_page"), callback_data=cd("bcust", bid, pg.page - 1))])
    if pg.page < pg.total_pages:
        rows.append([InlineKeyboardButton(text=t("btn_next_page"), callback_data=cd("bcust", bid, pg.page + 1))])
    rows.append([InlineKeyboardButton(text="🔎 جست‌وجو", callback_data=cd("bcust_search", bid)),
                 InlineKeyboardButton(text=t("btn_export_csv"), callback_data=cd("bcust_exp", bid))])
    rows.append([InlineKeyboardButton(text=t("btn_back"), callback_data=cd("bm", bid))])
    await show(callback, f"👥 <b>مشتریان «{html_safe(biz.name)}»</b>\nتعداد: {fa_num(len(profiles))}",
               InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bcust_search",))
async def customer_search_cb(callback: CallbackQuery, state: FSMContext, **data):
    await state.update_data(search_customer_business_id=int(args_of(callback.data)[1]))
    await state.set_state(AdminFlow.customer_search)
    await show(callback, "نام یا شماره موبایل مشتری را جست‌وجو کنید:")


@router.message(StateFilter(AdminFlow.customer_search))
async def customer_search_input(message: Message, session, user, state: FSMContext, **data):
    fsm = await state.get_data()
    bid = fsm.get("search_customer_business_id")
    if not bid:
        return
    await state.update_data(customer_search=(message.text or "").strip()[:100])
    await state.set_state(None)
    await message.answer("✅ جست‌وجو اعمال شد.")


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bcust_exp",))
async def customer_export_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    from aiogram.types import BufferedInputFile

    from app.services import ReportService
    bid = int(args_of(callback.data)[1])
    await active_business(session, user, state, business_id=bid)
    content, filename = await ReportService(session, user).export_business_customers(bid, fmt="csv")
    await callback.message.answer_document(BufferedInputFile(content, filename=filename))
    await callback.answer()


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bcust_det",))
async def customer_detail_cb(callback: CallbackQuery, session, user, **data):
    from app.database.models import CustomerProfile
    pid = int(args_of(callback.data)[1])
    profile = await session.get(CustomerProfile, pid)
    if not profile:
        await callback.answer(t("error_validation"), show_alert=True)
        return
    await AccessService(session, user).require_business_owner(profile.business_id, user)
    stats = await AppointmentRepository(session).profile_stats(profile.business_id, pid)
    text = (f"👤 <b>{profile.full_name}</b>\n📞 {profile.phone}\n"
            f"📅 اولین رزرو: {jalali_date(stats['first'].date()) if stats['first'] else '—'}\n"
            f"📅 آخرین رزرو: {jalali_date(stats['last'].date()) if stats['last'] else '—'}\n"
            f"📊 کل رزروها: {fa_num(stats['total'])} | موفق: {fa_num(stats['completed'])}\n"
            f"❌ لغو: {fa_num(stats['cancelled'])} | عدم مراجعه: {fa_num(stats['no_show'])}\n"
            f"💰 مجموع تکمیل‌شده: {fa_num(stats['revenue'])} تومان\n"
            f"📝 توضیحات: {profile.notes or '—'}")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✏️ توضیحات داخلی", callback_data=cd("bcust_note", profile.business_id, pid))],
        [InlineKeyboardButton(text=t("btn_back"), callback_data=cd("bcust", profile.business_id, 1))],
    ])
    await show(callback, text, kb)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bcust_note",))
async def customer_note_cb(callback: CallbackQuery, state: FSMContext, **data):
    args = args_of(callback.data)
    await state.update_data(note_customer_id=int(args[2]), note_business_id=int(args[1]))
    await state.set_state(AppointmentFlow.note)
    await show(callback, "توضیحات داخلی مشتری را وارد کنید:")


@router.message(StateFilter(AppointmentFlow.note))
async def customer_note_input(message: Message, session, user, state: FSMContext, **data):
    fsm = await state.get_data()
    if not fsm.get("note_customer_id"):
        return
    from app.database.models import CustomerProfile
    profile = await session.get(CustomerProfile, int(fsm["note_customer_id"]))
    if profile:
        profile.notes = (message.text or "").strip()[:2000]
        await session.flush()
    await state.clear()
    await message.answer("✅ توضیحات ذخیره شد.")
