"""Customer booking wizard, Jalali calendar, holds, waitlist, reschedule & cancel."""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

from aiogram import Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)
from jdatetime import date as jdate

from app.database.base import utcnow
from app.database.models.enums import BookingSource, ChangeSource
from app.handlers.helpers import appointment_detail_text, show
from app.keyboards.calendar import jalali_calendar
from app.keyboards.callback_data import args_of, cd
from app.keyboards.inline import (
    appointment_actions,
    back,
    booking_calendar,
    booking_services,
    booking_summary_keyboard,
    booking_times,
)
from app.localization import t
from app.repositories import BusinessRepository
from app.services import AccessService, BookingService, ReviewService, UserService, WaitlistService
from app.services.exceptions import BookingConflictError, DomainError
from app.states import AppointmentFlow, BookingFlow, ReviewFlow
from app.utils.pagination import paginate
from app.utils.persian import (
    fa_num,
    format_price,
    format_time,
    jalali_date,
    jalali_month_name,
    to_local,
)
from app.utils.phone import normalize_mobile

logger = logging.getLogger(__name__)
router = Router(name="customer-booking")


async def _start_service_selection(event, session, user, state: FSMContext, business_id: int, page: int = 1):
    biz = await BusinessRepository(session).get(business_id)
    if not biz:
        await show(event, t("no_businesses"))
        return
    if biz.status.value != "active":
        await show(event, t("booking_closed"), back("bc", business_id))
        return
    services = await BusinessRepository(session).services(business_id, active_only=True)
    if not services:
        await show(event, t("no_services"), back("bc", business_id))
        return
    pg = paginate(services, page, per_page=8)
    await state.update_data(business_id=business_id)
    await state.set_state(BookingFlow.service)
    text = t("booking_select_service") + f"\n\n🏢 {biz.name}"
    if isinstance(event, CallbackQuery):
        await show(event, text, booking_services(business_id, services, pg))
    else:
        await event.answer(text, reply_markup=booking_services(business_id, services, pg))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bk",))
async def select_service_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    await _start_service_selection(callback, session, user, state, int(args[1]), int(args[2]) if len(args) > 2 else 1)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bksvc",))
async def select_date_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    bid, sid = int(args[1]), int(args[2])
    biz = await BusinessRepository(session).get(bid)
    service = await BusinessRepository(session).service(bid, sid)
    if not biz or not service:
        await callback.answer(t("error_validation"), show_alert=True)
        return
    await state.update_data(business_id=bid, service_id=sid, hold_token=None)
    await state.set_state(BookingFlow.date)
    sch = BookingService(session, user).schedule
    now = utcnow()
    available = set(await sch.available_dates(biz, service, days=45, limit=45, now_utc=now))
    jtoday = jdate.today()
    text = (f"🛎 <b>{service.title}</b>\n⏱ {service.duration_minutes} دقیقه • "
            f"{format_price(service.price, service.price_display_mode)}\n\n" + t("booking_select_date"))
    kb = booking_calendar(bid, jtoday.year, jtoday.month, available)
    if isinstance(callback.message, Message) and callback.message.text:
        await show(callback, text, kb)
    else:
        await callback.message.answer(text, reply_markup=kb)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bkcal",))
async def calendar_month_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    bid, jy, jm = int(args[1]), int(args[2]), int(args[3])
    fsm = await state.get_data()
    sid = fsm.get("service_id")
    biz = await BusinessRepository(session).get(bid)
    service = await BusinessRepository(session).service(bid, sid) if sid else None
    if not biz or not service:
        await callback.answer(t("error_validation"), show_alert=True)
        return
    available = set(await BookingService(session, user).schedule.available_dates(biz, service, days=70, limit=70))
    await show(callback, f"📅 {jalali_month_name(jy, jm)} {jy}\n\n{t('booking_select_date')}",
               booking_calendar(bid, jy, jm, available))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bkday",))
async def select_time_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    bid, day_iso = int(args[1]), str(args[2])
    fsm = await state.get_data()
    sid = fsm.get("service_id")
    biz = await BusinessRepository(session).get(bid)
    service = await BusinessRepository(session).service(bid, sid) if sid else None
    if not biz or not service:
        await callback.answer(t("error_validation"), show_alert=True)
        return
    day = date.fromisoformat(day_iso)
    settings = await BusinessRepository(session).settings(bid)
    slots = await BookingService(session, user).schedule.generate_slots(biz, service, day)
    await state.update_data(business_id=bid, service_id=sid, day=day_iso, hold_token=None)
    await state.set_state(BookingFlow.time)
    if not slots:
        text = t("booking_no_slots") + (f"\n\n{t('booking_waitlist_join')}" if settings.waitlist_enabled else "")
        await show(callback, text, booking_times(bid, day, [], waitlist=settings.waitlist_enabled))
        return
    text = t("booking_select_time", date=jalali_date(day))
    await show(callback, text, booking_times(bid, day, slots[:18], waitlist=False))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bktm",))
async def hold_slot_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    bid, iso_start = int(args[1]), str(args[2])
    fsm = await state.get_data()
    sid = fsm.get("service_id")
    start = datetime.fromisoformat(iso_start)
    booking = BookingService(session, user)
    if fsm.get("hold_token"):
        await booking.release_hold(fsm["hold_token"], user)
    try:
        hold = await booking.create_hold(bid, sid, user, start)
    except BookingConflictError:
        await show(callback, t("booking_conflict_alt"), back("bkday", bid, fsm.get("day", start.date().isoformat()), 1))
        return
    await state.update_data(hold_token=hold.token, start_at=hold.start_at.isoformat())
    await state.set_state(BookingFlow.name)
    hint = f"\n\nپیشنهاد: {user.full_name}" if user.full_name != "—" else ""
    await show(callback, t("booking_enter_name") + hint)


@router.message(StateFilter(BookingFlow.name))
async def booking_name_input(message: Message, state: FSMContext, **data):
    name = (message.text or "").strip()
    if not 2 <= len(name) <= 180:
        await message.answer("نام معتبر نیست. حداقل ۲ کاراکتر وارد کنید:")
        return
    await state.update_data(customer_name=name)
    await state.set_state(BookingFlow.phone)
    kb = ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(
            text="📱 اشتراک‌گذاری شماره موبایل", request_contact=True)]],
        resize_keyboard=True, one_time_keyboard=True,
    )
    await message.answer(t("phone_prompt"), reply_markup=kb)


@router.message(StateFilter(BookingFlow.phone))
async def booking_phone_input(message: Message, state: FSMContext, session, user, **data):
    raw = message.contact.phone_number if message.contact else (message.text or "")
    phone = normalize_mobile(raw)
    if not phone:
        await message.answer(t("phone_invalid"))
        return
    fsm = await state.get_data()
    bid = int(fsm["business_id"])
    biz = await BusinessRepository(session).get(bid)
    service = await BusinessRepository(session).service(bid, int(fsm["service_id"]))
    start = datetime.fromisoformat(fsm["start_at"])
    await state.update_data(phone=phone, service_title=service.title,
                            duration=service.duration_minutes,
                            price_text=format_price(service.price, service.price_display_mode))
    await state.set_state(BookingFlow.summary)
    if user.phone != phone:
        await UserService(session, user).set_phone(user, phone)
    end_time = start + timedelta(minutes=service.duration_minutes)
    text = t("booking_summary",
             business=biz.name if biz else "—", service=service.title,
             date=jalali_date(to_local(start, (await BusinessRepository(session).settings(bid)).timezone).date()),
             start=format_time(to_local(start)), end=format_time(to_local(end_time)),
             duration=fa_num(service.duration_minutes),
             price=format_price(service.price, service.price_display_mode),
             customer=fsm["customer_name"], phone=phone,
             address=biz.address if biz and biz.address else "—",
             rules=biz.booking_rules if biz and biz.booking_rules else "—")
    await message.answer(text, reply_markup=booking_summary_keyboard())


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bkcnf",))
async def confirm_booking_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    fsm = await state.get_data()
    booking = BookingService(session, user)
    try:
        appt = await booking.create_booking(
            int(fsm["business_id"]), service_id=int(fsm["service_id"]),
            start_at=datetime.fromisoformat(fsm["start_at"]),
            customer_name=fsm["customer_name"], phone=fsm["phone"], actor=user,
            hold_token=fsm.get("hold_token"),
            source=BookingSource.DEEP_LINK if fsm.get("deep_link_business_id") == fsm["business_id"] else BookingSource.BOT,
        )
    except BookingConflictError:
        await state.clear()
        await show(callback, t("booking_conflict_alt"), back("bk", int(fsm["business_id"])))
        return
    await state.clear()
    biz = await BusinessRepository(session).get(appt.business_id)
    settings = await BusinessRepository(session).settings(appt.business_id)
    local = to_local(appt.start_at, settings.timezone)
    template = "booking_success" if appt.status.value == "confirmed" else "booking_success_pending"
    text = t(template, code=appt.public_code, customer=appt.customer_name,
             business=biz.name if biz else "—", service=appt.service_title_snapshot,
             date=jalali_date(local.date()) if local else "—",
             start=format_time(local), end=format_time(to_local(appt.end_at, settings.timezone)),
             address=biz.address if biz and biz.address else "—")
    await show(callback, text, appointment_actions(appt))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bkedt",))
async def edit_booking_cb(callback: CallbackQuery, state: FSMContext, **data):
    await state.set_state(BookingFlow.name)
    await show(callback, t("booking_enter_name"))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("wljoin",))
async def waitlist_join_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    bid, day_iso = int(args[1]), str(args[2])
    fsm = await state.get_data()
    sid = fsm.get("service_id")
    if not sid:
        services = await BusinessRepository(session).services(bid, active_only=True)
        sid = services[0].id if services else None
    if not sid:
        await callback.answer(t("no_services"), show_alert=True)
        return
    phone = fsm.get("phone") or user.phone
    if not phone:
        await state.update_data(waitlist_business_id=bid, waitlist_service_id=sid, waitlist_date=day_iso)
        await state.set_state(BookingFlow.waitlist)
        await show(callback, t("phone_prompt"))
        return
    await WaitlistService(session, user).join(
        bid, sid, user, fsm.get("customer_name") or user.full_name, phone, date.fromisoformat(day_iso)
    )
    await state.clear()
    await show(callback, t("waitlist_joined"), back("bc", bid))


@router.message(StateFilter(BookingFlow.waitlist))
async def waitlist_phone_input(message: Message, state: FSMContext, session, user, **data):
    phone = normalize_mobile(message.text or "")
    if not phone:
        await message.answer(t("phone_invalid"))
        return
    fsm = await state.get_data()
    await UserService(session, user).set_phone(user, phone)
    await WaitlistService(session, user).join(
        int(fsm["waitlist_business_id"]), int(fsm["waitlist_service_id"]), user,
        user.full_name, phone, date.fromisoformat(fsm["waitlist_date"]),
    )
    await state.clear()
    await message.answer(t("waitlist_joined"))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("wlclaim",))
async def waitlist_claim_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    entry_id = int(args_of(callback.data)[1])
    appt = await BookingService(session, user).claim_waitlist_offer(entry_id, user)
    await show(callback, await appointment_detail_text(session, appt), appointment_actions(appt))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("adet",))
async def appointment_detail_cb(callback: CallbackQuery, session, user, is_super_admin: bool, **data):
    appt_id = int(args_of(callback.data)[1])
    appt = await AccessService(session, user).require_appointment_access(appt_id, user)
    text = await appointment_detail_text(session, appt, business_mode=is_super_admin)
    await show(callback, text, appointment_actions(appt, business_mode=is_super_admin))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("acan",))
async def appointment_cancel_cb(callback: CallbackQuery, session, user, **data):
    appt_id = int(args_of(callback.data)[1])
    booking = BookingService(session, user)
    try:
        await booking.cancel_by_customer(appt_id, user)
    except DomainError as exc:
        await callback.answer(exc.user_message, show_alert=True)
        return
    await show(callback, t("appointment_cancelled"), back("m", "cust"))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("arsk",))
async def reschedule_start_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    appt_id = int(args_of(callback.data)[1])
    appt = await AccessService(session, user).require_appointment_access(appt_id, user)
    biz = await BusinessRepository(session).get(appt.business_id)
    service = await BusinessRepository(session).service(appt.business_id, appt.service_id) if appt.service_id else None
    if not biz or not service:
        await callback.answer(t("error_validation"), show_alert=True)
        return
    sch = BookingService(session, user).schedule
    available = set(await sch.available_dates(biz, service, days=60, limit=60))
    jtoday = jdate.today()
    await state.update_data(reschedule_appointment_id=appt_id)
    await state.set_state(AppointmentFlow.reschedule_date)
    kb = jalali_calendar(appt_id, jyear=jtoday.year, jmonth=jtoday.month,
                         available_dates=available, op="arskday")
    await show(callback, "🕒 تاریخ جدید را انتخاب کنید:", kb)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("arskcal",))
async def reschedule_month_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    appt_id, jy, jm = int(args[1]), int(args[2]), int(args[3])
    appt = await AccessService(session, user).require_appointment_access(appt_id, user)
    service = await BusinessRepository(session).service(appt.business_id, appt.service_id)
    biz = await BusinessRepository(session).get(appt.business_id)
    available = set(await BookingService(session, user).schedule.available_dates(biz, service, days=70, limit=70))
    await show(callback, f"📅 {jalali_month_name(jy, jm)} {jy}",
               jalali_calendar(appt_id, jyear=jy, jmonth=jm, available_dates=available, op="arskday"))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("arskday",))
async def reschedule_day_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    appt_id, day_iso = int(args[1]), str(args[2])
    appt = await AccessService(session, user).require_appointment_access(appt_id, user)
    service = await BusinessRepository(session).service(appt.business_id, appt.service_id)
    biz = await BusinessRepository(session).get(appt.business_id)
    slots = await BookingService(session, user).schedule.generate_slots(
        biz, service, date.fromisoformat(day_iso), exclude_appointment_id=appt.id
    )
    rows = []
    for i in range(0, len(slots), 3):
        rows.append([
            InlineKeyboardButton(
                text=format_time(to_local(s.start_at)),
                callback_data=cd("arsktm", appt_id, s.start_at.isoformat()),
            ) for s in slots[i: i + 3]
        ])
    rows.append([InlineKeyboardButton(
        text=t("btn_cancel"), callback_data=cd("cxl"))])
    await state.set_state(AppointmentFlow.reschedule_time)
    await show(callback, "ساعت جدید را انتخاب کنید:", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("arsktm",))
async def reschedule_confirm_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    appt_id, iso_start = int(args[1]), str(args[2])
    appt = await AccessService(session, user).require_appointment_access(appt_id, user)
    is_staff = (await AccessService(session, user).is_super_admin(user)
                or await AccessService(session, user).is_business_owner(appt.business_id, user))
    source = ChangeSource.BUSINESS if is_staff else ChangeSource.CUSTOMER
    try:
        updated = await BookingService(session, user).reschedule(
            appt_id, datetime.fromisoformat(iso_start), actor=user, source=source
        )
    except DomainError as exc:
        await callback.answer(exc.user_message, show_alert=True)
        return
    await state.clear()
    await show(callback, t("appointment_rescheduled"), appointment_actions(updated, business_mode=is_staff))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("arev",))
async def review_start_cb(callback: CallbackQuery, state: FSMContext, **data):
    appt_id = int(args_of(callback.data)[1])
    await state.update_data(review_appointment_id=appt_id)
    await state.set_state(ReviewFlow.rating)
    rows = [[InlineKeyboardButton(
        text="⭐" * n, callback_data=cd("revstar", appt_id, n)) for n in range(1, 6)]]
    rows.append([InlineKeyboardButton(
        text=t("btn_cancel"), callback_data=cd("cxl"))])
    await show(callback, t("review_prompt"),
               InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("revstar",))
async def review_rating_cb(callback: CallbackQuery, state: FSMContext, **data):
    args = args_of(callback.data)
    await state.update_data(review_appointment_id=int(args[1]), rating=int(args[2]))
    await state.set_state(ReviewFlow.text)
    await show(callback, t("review_text_prompt"),
               InlineKeyboardMarkup(
                   inline_keyboard=[[InlineKeyboardButton(
                       text=t("btn_skip"), callback_data=cd("revskip", int(args[1]))),
                       InlineKeyboardButton(text=t("btn_cancel"), callback_data=cd("cxl"))]]))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("revskip",))
async def review_skip_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    fsm = await state.get_data()
    await ReviewService(session, user).create(int(fsm["review_appointment_id"]), user, int(fsm["rating"]), "")
    await state.clear()
    await show(callback, t("review_saved"), back("m", "cust"))


@router.message(StateFilter(ReviewFlow.text))
async def review_text_input(message: Message, state: FSMContext, session, user, **data):
    fsm = await state.get_data()
    try:
        await ReviewService(session, user).create(
            int(fsm["review_appointment_id"]), user, int(fsm["rating"]), message.text or ""
        )
    except DomainError as exc:
        await message.answer(exc.user_message)
        return
    await state.clear()
    await message.answer(t("review_saved"))
