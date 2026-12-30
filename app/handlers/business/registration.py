"""Step-by-step business registration wizard with back/edit/preview and validation."""
from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.handlers.helpers import show
from app.keyboards.callback_data import args_of, cd
from app.keyboards.reply import cancel_keyboard
from app.localization import t
from app.services import BusinessService
from app.services.exceptions import DomainError
from app.states import BusinessRegistration
from app.utils.persian import fa_num
from app.utils.phone import is_valid_mobile
from app.utils.security import is_safe_text

router = Router(name="business-registration")

WIZARD_STEPS: list[tuple[str, State, str, str, str]] = [
    ("owner_name", BusinessRegistration.owner_name, "نام صاحب کسب‌وکار",
     "نام و نام خانوادگی خود را وارد کنید:", "text"),
    ("name", BusinessRegistration.name, "نام تجاری کسب‌وکار",
     "نام کسب‌وکار خود را وارد کنید:", "text"),
    ("category", BusinessRegistration.category, "صنف کاری",
     "صنف کسب‌وکار را از لیست انتخاب کنید:", "category"),
    ("description", BusinessRegistration.description, "توضیحات کسب‌وکار",
     "توضیح کوتاهی درباره کسب‌وکار خود بنویسید:", "text_opt"),
    ("phone", BusinessRegistration.phone, "شماره تماس",
     t("phone_prompt"), "phone"),
    ("city", BusinessRegistration.city, "شهر",
     "شهر محل فعالیت را وارد کنید:", "text_opt"),
    ("address", BusinessRegistration.address, "آدرس",
     "آدرس کامل را وارد کنید:", "text_opt"),
    ("location", BusinessRegistration.location, "موقعیت مکانی",
     "یک پین لوکیشن ارسال کنید یا «رد کردن» را بزنید:", "location"),
    ("owner_photo", BusinessRegistration.owner_photo, "تصویر پروفایل / لوگو",
     "تصویر پروفایل یا لوگو را ارسال کنید یا «رد کردن» را بزنید:", "photo"),
    ("cover_photo", BusinessRegistration.cover_photo, "تصویر اصلی کسب‌وکار",
     "تصویر اصلی کسب‌وکار را ارسال کنید یا «رد کردن» را بزنید:", "photo"),
    ("gallery", BusinessRegistration.gallery, "تصاویر گالری",
     "تصاویر گالری را یکی یکی ارسال کنید سپس «پایان» را بزنید:", "gallery"),
    ("instagram", BusinessRegistration.instagram, "آیدی اینستاگرام",
     "آیدی اینستاگرام را وارد کنید یا «رد کردن» را بزنید:", "text_opt"),
    ("social", BusinessRegistration.social, "شبکه‌های اجتماعی",
     "لینک شبکه اجتماعی را به شکل platform=https://... وارد کنید یا رد شوید:", "social"),
    ("website", BusinessRegistration.website, "وب‌سایت",
     "آدرس وب‌سایت (https://...) را وارد کنید یا رد شوید:", "url_opt"),
    ("booking_rules", BusinessRegistration.booking_rules, "قوانین رزرو",
     "قوانین رزرو و لغو را وارد کنید یا رد شوید:", "text_opt"),
]


def _nav_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t("btn_prev"), callback_data=cd("breg_back")),
         InlineKeyboardButton(text=t("btn_skip"), callback_data=cd("breg_skip")),
         InlineKeyboardButton(text=t("btn_cancel"), callback_data=cd("cxl"))],
    ])


def _step_kb(kind: str) -> InlineKeyboardMarkup | None:
    if kind == "gallery":
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=t("btn_done"), callback_data=cd("breg_skip"))],
            [InlineKeyboardButton(text=t("btn_prev"), callback_data=cd("breg_back")),
             InlineKeyboardButton(text=t("btn_cancel"), callback_data=cd("cxl"))],
        ])
    return _nav_kb()


async def _prompt_step(event, session, state: FSMContext, step: int):
    key, state_obj, title, hint, kind = WIZARD_STEPS[step]
    await state.update_data(step=step)
    await state.set_state(state_obj)
    text = t("bus_reg_step", step=fa_num(step + 1), total=fa_num(len(WIZARD_STEPS)),
             title=title, hint=hint)
    kb = _step_kb(kind)
    if kind == "category":
        cats = await BusinessService(session).categories()
        rows = [[InlineKeyboardButton(text=f"{c.icon} {c.name_fa}", callback_data=cd("breg_cat", c.id))]
                for c in cats]
        rows.append([InlineKeyboardButton(text=t("category_other"), callback_data=cd("breg_cat", -1))])
        rows.append([InlineKeyboardButton(text=t("btn_prev"), callback_data=cd("breg_back"))])
        kb = InlineKeyboardMarkup(inline_keyboard=rows)
    if isinstance(event, CallbackQuery):
        await show(event, text, kb)
    else:
        await event.answer(text, reply_markup=kb or cancel_keyboard())


@router.message(Command("newbusiness"))
@router.callback_query(lambda c: args_of(c.data)[:1] == ("breg",))
async def start_registration(event, session, user, state: FSMContext, **data):
    await state.clear()
    await state.update_data(reg={}, step=0, gallery=[])
    if isinstance(event, Message):
        await event.answer(t("bus_reg_welcome"), reply_markup=cancel_keyboard())
        await _prompt_step(event, session, state, 0)
    else:
        await show(event, t("bus_reg_welcome"), _nav_kb())
        await _prompt_step(event, session, state, 0)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("breg_cat",))
async def choose_category(callback: CallbackQuery, session, state: FSMContext, **data):
    cat_id = args_of(callback.data)[1]
    fsm = await state.get_data()
    reg = dict(fsm.get("reg", {}))
    reg["category_id"] = int(cat_id)
    if int(cat_id) == -1:
        await state.update_data(reg=reg)
        await state.set_state(BusinessRegistration.edit_field)
        await state.update_data(custom_category=True)
        await show(callback, "نام صنف دلخواه خود را وارد کنید:")
        return
    await state.update_data(reg=reg)
    await _advance(callback, session, state)


@router.message(StateFilter(BusinessRegistration.edit_field))
async def custom_category_input(message: Message, session, state: FSMContext, **data):
    fsm = await state.get_data()
    if fsm.get("custom_category"):
        reg = dict(fsm.get("reg", {}))
        reg["category_custom_name"] = (message.text or "").strip()[:120] or "سایر"
        await state.update_data(reg=reg, custom_category=False)
        await _advance(message, session, state)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("breg_back",))
async def back_step(callback: CallbackQuery, session, state: FSMContext, **data):
    step = int((await state.get_data()).get("step", 0))
    await _prompt_step(callback, session, state, max(0, step - 1))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("breg_skip",))
async def skip_step(callback: CallbackQuery, session, state: FSMContext, **data):
    await _advance(callback, session, state)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("breg_pub",))
async def publish_business(callback: CallbackQuery, session, user, state: FSMContext, **data):
    fsm = await state.get_data()
    reg = dict(fsm.get("reg", {}))
    reg["gallery_file_ids"] = fsm.get("gallery", [])
    try:
        biz = await BusinessService(session, user).complete_registration(user, reg)
    except DomainError as exc:
        await callback.answer(exc.user_message, show_alert=True)
        return
    await state.clear()
    extra = (t("bus_reg_pending_admin") if biz.status.value == "pending" else t("bus_reg_active"))
    text = t("bus_reg_completed", status=t("status_" + biz.status.value), extra=extra)
    from app.keyboards.inline import business_menu
    await show(callback, text, business_menu(biz) if biz.status.value == "active" else None)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("breg_edit",))
async def edit_registration(callback: CallbackQuery, session, state: FSMContext, **data):
    await _prompt_step(callback, session, state, 0)


@router.message(StateFilter(BusinessRegistration))
async def wizard_input(message: Message, session, state: FSMContext, **data):
    fsm = await state.get_data()
    step = int(fsm.get("step", 0))
    key, _, _, _, kind = WIZARD_STEPS[step]
    reg = dict(fsm.get("reg", {}))
    gallery = list(fsm.get("gallery", []))

    if message.text and message.text.strip().lower() in ("/cancel", t("btn_cancel")):
        await state.clear()
        await message.answer(t("cancelled"))
        return
    if kind == "category":
        await message.answer("لطفاً از دکمه‌های صنف استفاده کنید.")
        return
    if kind == "location":
        if message.location:
            reg["latitude"] = message.location.latitude
            reg["longitude"] = message.location.longitude
        await state.update_data(reg=reg)
        await _advance(message, session, state)
        return
    if kind in ("photo", "gallery"):
        if message.photo:
            file_id = message.photo[-1].file_id
            if kind == "photo":
                reg[key] = file_id
                await state.update_data(reg=reg)
                await _advance(message, session, state)
                return
            gallery.append(file_id)
            await state.update_data(gallery=gallery)
            await message.answer(f"✅ {fa_num(len(gallery))} تصویر ذخیره شد. تصویر بعدی یا «پایان»:")
            return
        if kind == "photo":
            await message.answer("تصویر معتبر ارسال کنید یا «رد کردن» بزنید.")
            return
        await state.update_data(reg=reg, gallery=gallery)
        await _advance(message, session, state)
        return

    raw = (message.text or "").strip()
    if kind == "phone":
        if not is_valid_mobile(raw):
            await message.answer(t("phone_invalid"))
            return
        from app.utils.phone import normalize_mobile
        reg[key] = normalize_mobile(raw)
    elif kind == "url_opt":
        if raw:
            if not raw.startswith(("http://", "https://")):
                await message.answer("لینک باید با https:// شروع شود.")
                return
            reg[key] = raw
    elif kind == "social":
        if "=" in raw:
            platform, _, url = raw.partition("=")
            if url.startswith(("http://", "https://")):
                reg.setdefault("social_links", {})[platform.strip()[:40]] = url.strip()[:500]
            else:
                await message.answer("لینک باید با https:// شروع شود. مثال: telegram=https://t.me/username")
                return
    elif kind == "text":
        if not raw or not is_safe_text(raw, 1000):
            await message.answer("ورودی معتبر نیست. متن کوتاهی وارد کنید:")
            return
        reg[key] = raw
    elif kind == "text_opt":
        if raw and not is_safe_text(raw, 4000):
            await message.answer("متن نامعتبر است.")
            return
        reg[key] = raw or None
    await state.update_data(reg=reg)
    await _advance(message, session, state)


async def _advance(event, session, state: FSMContext):
    fsm = await state.get_data()
    step = int(fsm.get("step", 0)) + 1
    if step < len(WIZARD_STEPS):
        await _prompt_step(event, session, state, step)
        return
    await _show_preview(event, session, state)


async def _show_preview(event, session, state: FSMContext):
    fsm = await state.get_data()
    reg = fsm.get("reg", {})
    cats = await BusinessService(session).categories()
    cat_name = "سایر" if reg.get("category_id") in (None, -1) else next(
        (c.name_fa for c in cats if c.id == reg.get("category_id")), "سایر"
    )
    lines = [f"• نام صاحب کسب‌وکار: {reg.get('owner_name', '—')}",
             f"• نام تجاری: {reg.get('name', '—')}",
             f"• صنف: {cat_name}",
             f"• توضیحات: {reg.get('description') or '—'}",
             f"• شماره تماس: {reg.get('phone', '—')}",
             f"• شهر: {reg.get('city') or '—'}",
             f"• آدرس: {reg.get('address') or '—'}",
             f"• موقعیت: {'ثبت شد' if reg.get('latitude') else '—'}",
             f"• لوگو: {'ثبت شد' if reg.get('owner_photo_file_id') else '—'}",
             f"• تصویر اصلی: {'ثبت شد' if reg.get('cover_photo_file_id') else '—'}",
             f"• گالری: {fa_num(len(fsm.get('gallery', [])))} تصویر",
             f"• اینستاگرام: {reg.get('instagram') or '—'}",
             f"• وب‌سایت: {reg.get('website') or '—'}",
             f"• قوانین رزرو: {reg.get('booking_rules') or '—'}"]
    text = t("bus_reg_preview", summary="\n".join(lines))
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t("btn_confirm_publish"), callback_data=cd("breg_pub"))],
        [InlineKeyboardButton(text=t("btn_edit"), callback_data=cd("breg_edit")),
         InlineKeyboardButton(text=t("btn_prev"), callback_data=cd("breg_back"))],
        [InlineKeyboardButton(text=t("btn_cancel"), callback_data=cd("cxl"))],
    ])
    await state.set_state(BusinessRegistration.preview)
    await show(event, text, kb)


