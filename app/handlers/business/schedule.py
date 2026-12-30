"""Working hours, breaks, holidays and per-date schedule overrides."""
from __future__ import annotations

from datetime import date

from aiogram import Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.handlers.helpers import active_business, show
from app.keyboards.callback_data import args_of, cd
from app.localization import t
from app.repositories import BusinessRepository
from app.services import ScheduleService
from app.services.exceptions import DomainError
from app.states import ScheduleWizard
from app.utils.persian import (
    WEEKDAYS_FA,
    fa_num,
    format_time,
    jalali_date,
    parse_jalali_date,
    parse_time,
)
from app.utils.text import html_safe

router = Router(name="business-schedule")


@router.message(Command("schedule"))
@router.callback_query(lambda c: args_of(c.data)[:1] == ("bsch",))
async def schedule_menu(event, session, user, state: FSMContext, **data):
    bid = args_of(event.data)[1] if isinstance(event, CallbackQuery) and len(args_of(event.data)) > 1 else None
    biz = await active_business(session, user, state, business_id=int(bid) if bid else None)
    hours = await ScheduleService(session, user).working_hours(biz.id)
    by_weekday = {h.weekday: h for h in hours}
    lines = [f"🕒 <b>برنامه کاری «{html_safe(biz.name)}»</b>", ""]
    for wd in range(7):
        wh = by_weekday.get(wd)
        if not wh or not wh.is_active or not wh.intervals:
            lines.append(f"• {WEEKDAYS_FA[wd]}: تعطیل")
        else:
            parts = [f"{format_time(iv.start_time)}–{format_time(iv.end_time)} (ظرفیت {fa_num(iv.capacity)})"
                     for iv in wh.intervals if iv.is_active]
            extra = f" | استراحت {format_time(wh.break_start)}–{format_time(wh.break_end)}" if wh.break_start else ""
            lines.append(f"• {WEEKDAYS_FA[wd]}: {'، '.join(parts)}{extra} | گام {fa_num(wh.slot_interval_minutes)}د")
    rows = [[InlineKeyboardButton(text=WEEKDAYS_FA[wd], callback_data=cd("bsch_day", biz.id, wd))
             for wd in range(0, 4)],
            [InlineKeyboardButton(text=WEEKDAYS_FA[wd], callback_data=cd("bsch_day", biz.id, wd))
             for wd in range(4, 7)],
            [InlineKeyboardButton(text="📅 تعطیلات اختصاصی", callback_data=cd("bsch_hol", biz.id)),
             InlineKeyboardButton(text="🗓 استثناها و بازه‌های خاص", callback_data=cd("bsch_ovr", biz.id))],
            [InlineKeyboardButton(text=t("btn_back"), callback_data=cd("bm", biz.id))]]
    await show(event, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bsch_day",))
async def weekday_menu_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    bid, wd = int(args[1]), int(args[2])
    biz = await active_business(session, user, state, business_id=bid)
    wh = await BusinessRepository(session).working_hour(bid, wd)
    active = bool(wh and wh.is_active)
    text = (f"📌 <b>{WEEKDAYS_FA[wd]}</b> — «{html_safe(biz.name)}»\n"
            f"وضعیت: {'فعال' if active else 'تعطیل'}\n"
            + (await ScheduleService(session, user).schedule.text_summary(biz, [wh]) if wh else ""))
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"{'❌ تعطیل کنید' if active else '✅ فعال کنید'}",
                              callback_data=cd("bsch_tog", bid, wd, 0 if active else 1))],
        [InlineKeyboardButton(text="✏️ تنظیم بازه‌ها و استراحت", callback_data=cd("bsch_edit", bid, wd))]
        if active else [],
        [InlineKeyboardButton(text=t("btn_back"), callback_data=cd("bsch", bid))],
    ])
    await show(callback, text, kb)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bsch_tog",))
async def weekday_toggle_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    bid, wd, active = int(args[1]), int(args[2]), bool(args[3])
    await active_business(session, user, state, business_id=bid)
    wh = await BusinessRepository(session).working_hour(bid, wd)
    intervals = (
        [{"start": format_time(iv.start_time, digits=False), "end": format_time(iv.end_time, digits=False),
          "capacity": iv.capacity} for iv in wh.intervals]
        if wh else [{"start": "09:00", "end": "17:00", "capacity": 1}]
    )
    await ScheduleService(session, user).set_weekday(
        bid, wd, is_active=active, intervals=intervals if active else [],
        slot_interval_minutes=wh.slot_interval_minutes if wh else 30,
        break_start=wh.break_start if wh else None,
        break_end=wh.break_end if wh else None,
        capacity=wh.capacity if wh else 1,
    )
    await weekday_menu_cb(callback, session, user, state, **data)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bsch_edit",))
async def weekday_edit_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    bid, wd = int(args[1]), int(args[2])
    await active_business(session, user, state, business_id=bid)
    wh = await BusinessRepository(session).working_hour(bid, wd)
    existing = ", ".join(f"{format_time(iv.start_time, False)}-{format_time(iv.end_time, False)}:{iv.capacity}"
                         for iv in wh.intervals) if wh else ""
    await state.update_data(schedule_business_id=bid, schedule_weekday=wd, schedule_intervals_text=existing)
    await state.set_state(ScheduleWizard.interval_start)
    await show(callback,
               "بازه‌های کاری را به فرمت SUB_START-SUB_END:ظرفیت وارد کنید (با کاما جدا شوید):\n"
               "مثال: 09:00-13:00:2,16:00-21:00\n\n" + (f"م monetary فعلی: {existing}" if existing else "").replace("م monetary", "مقدار فعلی"))


@router.message(StateFilter(ScheduleWizard.interval_start))
async def intervals_input(message: Message, state: FSMContext, **data):
    raw = (message.text or "").strip()
    intervals = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        chunks = part.split(":")
        times = chunks[0].split("-")
        if len(times) != 2:
            await message.answer("فرمت نامعتبر. مثال: 09:00-13:00:2,16:00-21:00")
            return
        start, end = parse_time(times[0]), parse_time(times[1])
        if not start or not end:
            await message.answer("ساعت نامعتبر است. مثال: 09:00")
            return
        cap = int(chunks[1]) if len(chunks) > 1 and chunks[1].isdigit() else 1
        intervals.append({"start": start.strftime("%H:%M"), "end": end.strftime("%H:%M"), "capacity": cap})
    if not intervals:
        await message.answer("حداقل یک بازه وارد کنید:")
        return
    await state.update_data(schedule_intervals=intervals)
    await state.set_state(ScheduleWizard.step_minutes)
    await message.answer("فاصله بین نوبت‌ها بر حسب دقیقه (مثلاً ۳۰):")


@router.message(StateFilter(ScheduleWizard.step_minutes))
async def step_input(message: Message, state: FSMContext, **data):
    raw = (message.text or "").strip().translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
    if not raw.isdigit() or not 5 <= int(raw) <= 480:
        await message.answer("عددی بین ۵ و ۴۸۰ وارد کنید:")
        return
    await state.update_data(schedule_step=int(raw))
    await state.set_state(ScheduleWizard.break_start)
    await message.answer("ساعت شروع استراحت را وارد کنید یا «رد کردن» (مثلاً 13:00):")


@router.message(StateFilter(ScheduleWizard.break_start))
async def break_start_input(message: Message, state: FSMContext, **data):
    raw = (message.text or "").strip()
    if raw.lower() in (t("btn_skip"), "/cancel", "-", t("btn_cancel")):
        await state.update_data(schedule_break_start=None, schedule_break_end=None)
        await _save_weekday(message, state, **data)
        return
    parsed = parse_time(raw)
    if not parsed:
        await message.answer("ساعت نامعتبر است. مثال: 13:00 یا «رد کردن»:")
        return
    await state.update_data(schedule_break_start=parsed)
    await state.set_state(ScheduleWizard.break_end)
    await message.answer("ساعت پایان استراحت را وارد کنید (مثلاً 16:00):")


@router.message(StateFilter(ScheduleWizard.break_end))
async def break_end_input(message: Message, state: FSMContext, **data):
    parsed = parse_time(message.text or "")
    if not parsed:
        await message.answer("ساعت نامعتبر است. مثال: 16:00")
        return
    await state.update_data(schedule_break_end=parsed)
    await _save_weekday(message, state, **data)


async def _save_weekday(message: Message, state: FSMContext, session=None, user=None, **data):
    fsm = await state.get_data()
    try:
        await ScheduleService(session, user).set_weekday(
            int(fsm["schedule_business_id"]), int(fsm["schedule_weekday"]),
            is_active=True, intervals=fsm["schedule_intervals"],
            slot_interval_minutes=fsm["schedule_step"],
            break_start=fsm.get("schedule_break_start"),
            break_end=fsm.get("schedule_break_end"),
            capacity=max((i["capacity"] for i in fsm["schedule_intervals"]), default=1),
        )
    except DomainError as exc:
        await message.answer(exc.user_message)
        return
    await state.clear()
    await message.answer("✅ برنامه کاری این روز ذخیره شد.")


# ---- Holidays ----

@router.callback_query(lambda c: args_of(c.data)[:1] == ("bsch_hol",))
async def holidays_menu_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    bid = int(args_of(callback.data)[1])
    biz = await active_business(session, user, state, business_id=bid)
    from sqlalchemy import select

    from app.database.models import BusinessHoliday
    rows_db = list((await session.execute(select(BusinessHoliday).where(
        BusinessHoliday.business_id == bid).order_by(BusinessHoliday.date)
    )).scalars())
    lines = [f"📅 <b>تعطیلات اختصاصی «{html_safe(biz.name)}»</b>", ""]
    kb_rows = [[InlineKeyboardButton(text=f"🗑 {jalali_date(h.date)} — {h.reason or 'تعطیل'}",
                                     callback_data=cd("bsch_hol_del", bid, h.date.isoformat()))]
               for h in rows_db[-15:]]
    if not rows_db:
        lines.append("تعطیل اختصاصی ثبت نشده است.")
    kb_rows.append([InlineKeyboardButton(text="➕ افزودن تاریخ تعطیل", callback_data=cd("bsch_hol_add", bid))])
    kb_rows.append([InlineKeyboardButton(text=t("btn_back"), callback_data=cd("bsch", bid))])
    await show(callback, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=kb_rows))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bsch_hol_add",))
async def holiday_add_cb(callback: CallbackQuery, state: FSMContext, **data):
    await state.update_data(schedule_business_id=int(args_of(callback.data)[1]))
    await state.set_state(ScheduleWizard.holiday_date)
    await show(callback, "تاریخ تعطیل را به صورت شمسی YYYY/MM/DD وارد کنید (مثال 1405/01/01):")


@router.message(StateFilter(ScheduleWizard.holiday_date))
async def holiday_date_input(message: Message, session, user, state: FSMContext, **data):
    day = parse_jalali_date(message.text or "")
    if not day:
        await message.answer(t("invalid_date"))
        return
    bid = int((await state.get_data())["schedule_business_id"])
    await ScheduleService(session, user).add_holiday(bid, day, (message.text or "").strip())
    await state.clear()
    await message.answer(f"✅ {jalali_date(day)} به تعطیلات اضافه شد.")


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bsch_hol_del",))
async def holiday_delete_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    await active_business(session, user, state, business_id=int(args[1]))
    await ScheduleService(session, user).remove_holiday(int(args[1]), date.fromisoformat(str(args[2])))
    await holidays_menu_cb(callback, session, user, state, **data)


# ---- Per-date overrides ----

@router.callback_query(lambda c: args_of(c.data)[:1] == ("bsch_ovr",))
async def overrides_menu_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    bid = int(args_of(callback.data)[1])
    biz = await active_business(session, user, state, business_id=bid)
    from sqlalchemy import select

    from app.database.models import BusinessScheduleOverride
    rows_db = list((await session.execute(select(BusinessScheduleOverride).where(
        BusinessScheduleOverride.business_id == bid).order_by(BusinessScheduleOverride.date)
    )).scalars())
    lines = [f"🗓 <b>استثنای برنامه «{html_safe(biz.name)}»</b>", ""]
    kb_rows = []
    for ov in rows_db[-15:]:
        desc = "باز" if ov.is_open else "تعطیل"
        if ov.block_online_booking:
            desc += " (بدون رزرو آنلاین)"
        lines.append(f"• {jalali_date(ov.date)}: {desc} {ov.reason or ''}")
        kb_rows.append([InlineKeyboardButton(text=f"🗑 {jalali_date(ov.date)}",
                                             callback_data=cd("bsch_ovr_del", bid, ov.date.isoformat()))])
    if not rows_db:
        lines.append("استثنایی ثبت نشده است.")
    kb_rows.append([InlineKeyboardButton(text="➕ افزودن استثنا", callback_data=cd("bsch_ovr_add", bid))])
    kb_rows.append([InlineKeyboardButton(text=t("btn_back"), callback_data=cd("bsch", bid))])
    await show(callback, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=kb_rows))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bsch_ovr_add",))
async def override_add_cb(callback: CallbackQuery, state: FSMContext, **data):
    await state.update_data(schedule_business_id=int(args_of(callback.data)[1]))
    await state.set_state(ScheduleWizard.override_date)
    await show(callback, "تاریخ استثنا را به شمسی YYYY/MM/DD وارد کنید:")


@router.message(StateFilter(ScheduleWizard.override_date))
async def override_date_input(message: Message, state: FSMContext, **data):
    day = parse_jalali_date(message.text or "")
    if not day:
        await message.answer(t("invalid_date"))
        return
    bid = int((await state.get_data())["schedule_business_id"])
    await state.update_data(schedule_override_date=day.isoformat())
    await state.set_state(ScheduleWizard.override_open)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ باز با ساعات دلخواه", callback_data=cd("bsch_ovr_open", bid, day.isoformat(), 1))],
        [InlineKeyboardButton(text="⛔ تعطیل", callback_data=cd("bsch_ovr_open", bid, day.isoformat(), 0))],
        [InlineKeyboardButton(text="🚫 باز فقط حضوری (مسدود آنلاین)", callback_data=cd("bsch_ovr_open", bid, day.isoformat(), 2))],
    ])
    await message.answer("وضعیت این تاریخ را انتخاب کنید:", reply_markup=kb)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bsch_ovr_open",))
async def override_open_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    bid, day_iso, mode = int(args[1]), str(args[2]), int(args[3])
    await active_business(session, user, state, business_id=bid)
    day = date.fromisoformat(day_iso)
    if mode == 0:
        await ScheduleService(session, user).set_override(bid, day, is_open=False)
        await state.clear()
        await overrides_menu_cb(callback, session, user, state, **data)
    elif mode == 2:
        await ScheduleService(session, user).set_override(bid, day, is_open=True, block_online_booking=True)
        await state.clear()
        await overrides_menu_cb(callback, session, user, state, **data)
    else:
        await state.update_data(schedule_business_id=bid, schedule_override_date=day_iso)
        await state.set_state(ScheduleWizard.override_start)
        await show(callback, "ساعات کاری این تاریخ را به فرمت 09:00-13:00,16:00-21:00 وارد کنید:")


@router.message(StateFilter(ScheduleWizard.override_start))
async def override_intervals_input(message: Message, session, user, state: FSMContext, **data):
    raw = (message.text or "").strip()
    intervals = []
    for part in raw.split(","):
        times = part.strip().split("-")
        if len(times) != 2:
            await message.answer("فرمت نامعتبر. مثال: 09:00-13:00,16:00-21:00")
            return
        start, end = parse_time(times[0]), parse_time(times[1])
        if not start or not end:
            await message.answer("ساعت نامعتبر است.")
            return
        intervals.append({"start": start.strftime("%H:%M"), "end": end.strftime("%H:%M"), "capacity": 1})
    fsm = await state.get_data()
    try:
        await ScheduleService(session, user).set_override(
            int(fsm["schedule_business_id"]), date.fromisoformat(fsm["schedule_override_date"]),
            is_open=True, intervals=intervals,
        )
    except DomainError as exc:
        await message.answer(exc.user_message)
        return
    await state.clear()
    await message.answer("✅ استثنای برنامه ذخیره شد.")


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bsch_ovr_del",))
async def override_delete_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    await active_business(session, user, state, business_id=int(args[1]))
    await ScheduleService(session, user).remove_override(int(args[1]), date.fromisoformat(str(args[2])))
    await overrides_menu_cb(callback, session, user, state, **data)
