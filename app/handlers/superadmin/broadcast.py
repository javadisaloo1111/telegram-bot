"""Super-admin & business-owner broadcast campaign wizard with preview and stop control."""
from __future__ import annotations

import asyncio

from aiogram import Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.database.models.enums import BroadcastAudience
from app.handlers.helpers import show
from app.keyboards.callback_data import args_of, cd
from app.keyboards.inline import back, broadcast_audiences
from app.localization import t
from app.services import BroadcastService
from app.services.exceptions import DomainError
from app.states import AdminFlow
from app.utils.persian import fa_num
from app.utils.text import html_safe

router = Router(name="superadmin-broadcast")


@router.message(Command("broadcast"))
@router.callback_query(lambda c: args_of(c.data)[:1] == ("abc",))
async def broadcast_start(event, is_super_admin: bool, **data):
    if not is_super_admin:
        await show(event, t("error_access"))
        return
    await show(event, "📨 <b>پیام همگانی</b>\n\nگیرندگان را انتخاب کنید:", broadcast_audiences())


@router.callback_query(lambda c: args_of(c.data)[:1] == ("abc_aud",))
async def audience_cb(callback: CallbackQuery, state: FSMContext, **data):
    audience = BroadcastAudience(str(args_of(callback.data)[1]))
    await state.update_data(broadcast_audience=audience.value)
    needs_filter = audience in (BroadcastAudience.CATEGORY, BroadcastAudience.CITY,
                                BroadcastAudience.BUSINESS, BroadcastAudience.USER)
    if needs_filter:
        await state.set_state(AdminFlow.broadcast_filter)
        labels = {
            BroadcastAudience.CATEGORY: "شناسه عددی صنف (مثلاً ۱):",
            BroadcastAudience.CITY: "نام شهر را وارد کنید:",
            BroadcastAudience.BUSINESS: "شناسه عددی کسب‌وکار (مثلاً ۱):",
            BroadcastAudience.USER: "شناسه عددی کاربر (مثلاً ۱):",
        }
        await show(callback, labels[audience] + "\n\nبرای لغو /cancel را ارسال کنید.")
        return
    await state.set_state(AdminFlow.broadcast_content)
    await show(callback, t("broadcast_prompt") + "\n\nمتن یا رسانه (عکس/ویدیو/فایل با کپشن) ارسال کنید.")


@router.message(StateFilter(AdminFlow.broadcast_filter))
async def broadcast_filter_input(message: Message, session, state: FSMContext, **data):
    fsm = await state.get_data()
    audience = BroadcastAudience(fsm["broadcast_audience"])
    raw = (message.text or "").strip()
    filt: dict = {}
    if audience in (BroadcastAudience.CATEGORY, BroadcastAudience.BUSINESS, BroadcastAudience.USER):
        clean = raw.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
        if not clean.isdigit():
            await message.answer("شناسه عددی معتبر وارد کنید:")
            return
        filt["category_id" if audience == BroadcastAudience.CATEGORY
             else "user_id" if audience == BroadcastAudience.USER else "business_id"] = int(clean)
    else:
        filt["city"] = raw
    await state.update_data(broadcast_filter=filt)
    await state.set_state(AdminFlow.broadcast_content)
    await message.answer(t("broadcast_prompt"))


@router.message(StateFilter(AdminFlow.broadcast_content))
async def broadcast_content_input(message: Message, session, user, state: FSMContext, bot, **data):
    fsm = await state.get_data()
    text = message.caption or message.text
    photo = message.photo[-1].file_id if message.photo else None
    video = message.video.file_id if message.video else None
    doc = message.document.file_id if message.document else None
    if not any([text, photo, video, doc]):
        await message.answer("متن یا رسانه پیام الزامی است.")
        return
    svc = BroadcastService(session, user, bot)
    audience = BroadcastAudience(fsm["broadcast_audience"]) if fsm.get("broadcast_audience") else BroadcastAudience.BUSINESS_CUSTOMERS
    filt = fsm.get("broadcast_filter") or {}
    bid = fsm.get("business_broadcast_id")
    if bid and not fsm.get("broadcast_audience"):
        filt = {}
    try:
        recipients = await svc.resolve_recipients(audience, filter_json=filt, business_id=bid)
    except DomainError as exc:
        await message.answer(exc.user_message)
        return
    await state.update_data(
        broadcast_content=text[:4000] if text else None,
        broadcast_photo=photo, broadcast_video=video, broadcast_document=doc,
    )
    await state.set_state(None)
    audience_label = f"مشتریان کسب‌وکار #{bid}" if bid else audience.value
    preview = t("broadcast_preview", gtext=html_safe(text or "[رسانه]"),
                audience=html_safe(audience_label), count=fa_num(len(recipients)))
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ ارسال کن", callback_data=cd("abc_send"))],
        [InlineKeyboardButton(text=t("btn_cancel"), callback_data=cd("cxl"))],
    ])
    await message.answer(preview, reply_markup=kb)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("abc_send",))
async def broadcast_send_cb(callback: CallbackQuery, session, user, state: FSMContext, bot, **data):
    fsm = await state.get_data()
    audience = BroadcastAudience(fsm.get("broadcast_audience") or BroadcastAudience.BUSINESS_CUSTOMERS.value)
    svc = BroadcastService(session, user, bot)
    try:
        campaign, count = await svc.create_campaign(
            audience=audience, text=fsm.get("broadcast_content"),
            photo_file_id=fsm.get("broadcast_photo"), video_file_id=fsm.get("broadcast_video"),
            document_file_id=fsm.get("broadcast_document"),
            filter_json=fsm.get("broadcast_filter") or {},
            business_id=fsm.get("business_broadcast_id"),
        )
    except DomainError as exc:
        await callback.answer(exc.user_message, show_alert=True)
        return
    await state.clear()
    # Start delivery in background without blocking this update
    from app.background.jobs import run_broadcasts_once
    asyncio.create_task(run_broadcasts_once(svc))
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⏹ توقف ارسال", callback_data=cd("abc_stop", campaign.id))],
        [InlineKeyboardButton(text="📊 وضعیت", callback_data=cd("abc_status", campaign.id))],
        [InlineKeyboardButton(text=t("btn_back"), callback_data=cd("am"))],
    ])
    await show(callback, t("broadcast_started") + f"\nتعداد گیرندگان: {fa_num(count)}\nکمپین: #{campaign.id}", kb)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("abc_stop",))
async def broadcast_stop_cb(callback: CallbackQuery, session, user, **data):
    cid = int(args_of(callback.data)[1])
    await BroadcastService(session, user).stop_campaign(cid)
    await show(callback, "⏹ ارسال کمپین متوقف شد.", back("am"))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("abc_status",))
async def broadcast_status_cb(callback: CallbackQuery, session, user, **data):
    cid = int(args_of(callback.data)[1])
    text = await BroadcastService(session, user).campaign_summary(cid)
    await show(callback, text, back("abc_status", cid))
