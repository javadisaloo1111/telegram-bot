"""Business service catalog & service categories management wizard."""
from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.handlers.helpers import active_business, show
from app.keyboards.callback_data import args_of, cd
from app.localization import t
from app.repositories import BusinessRepository
from app.services import ServiceCatalog
from app.services.exceptions import DomainError
from app.states import ServiceWizard
from app.utils.persian import fa_num, format_price
from app.utils.text import html_safe

router = Router(name="business-services")

STEPS: list[tuple[str, State, str]] = [
    ("title", ServiceWizard.title, "عنوان خدمت را وارد کنید:"),
    ("description", ServiceWizard.description, "توضیحات خدمت را وارد کنید یا رد شوید:"),
    ("duration_minutes", ServiceWizard.duration, "مدت زمان خدمت بر حسب دقیقه (۵ تا ۶۰۰):"),
    ("price_display_mode", ServiceWizard.price_mode, "حالت نمایش قیمت را انتخاب کنید:"),
    ("price", ServiceWizard.price, "قیمت خدمت به تومان را وارد کنید:"),
    ("buffer_after_minutes", ServiceWizard.buffer, "زمان استراحت پس از خدمت (دقیقه، ۰ تا ۲۴۰):"),
    ("capacity", ServiceWizard.capacity, "ظرفیت هم‌زمان خدمت (۱ تا ۵۰):"),
    ("online_booking", ServiceWizard.online, "امکان رزرو آنلاین این خدمت فعال باشد؟"),
    ("is_active", ServiceWizard.active, "خدمت فعال باشد؟"),
    ("sort_order", ServiceWizard.sort_order, "ترتیب نمایش (عدد):"),
    ("photo_file_id", ServiceWizard.photo, "تصویر خدمت را ارسال کنید یا رد شوید:"),
]

BOOL_KEYS = {"online_booking", "is_active"}
INT_KEYS = {"duration_minutes", "buffer_after_minutes", "capacity", "sort_order"}


def _wizard_kb(step: int) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=t("btn_prev"), callback_data=cd("svc_back")),
             InlineKeyboardButton(text=t("btn_skip"), callback_data=cd("svc_skip")),
             InlineKeyboardButton(text=t("btn_cancel"), callback_data=cd("cxl"))]]
    if step == 0:
        rows[0].pop(0)
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _prompt(event, session, state: FSMContext, step: int):
    key, state_obj, prompt = STEPS[step]
    await state.update_data(step=step)
    await state.set_state(state_obj)
    kb = _wizard_kb(step)
    if key == "price_display_mode":
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="💰 قیمت ثابت (تومان)", callback_data=cd("svc_pm", "fixed"))],
            [InlineKeyboardButton(text="📞 تماس بگیرید", callback_data=cd("svc_pm", "call"))],
            [InlineKeyboardButton(text="🤝 قیمت توافقی", callback_data=cd("svc_pm", "negotiable"))],
        ])
    elif key in BOOL_KEYS:
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=t("btn_yes"), callback_data=cd("svc_bool", 1)),
             InlineKeyboardButton(text=t("btn_no"), callback_data=cd("svc_bool", 0))],
        ])
    text = f"✏️ مرحله {fa_num(step + 1)} از {fa_num(len(STEPS))}\n\n{prompt}"
    if isinstance(event, CallbackQuery):
        await show(event, text, kb)
    else:
        await event.answer(text, reply_markup=kb)


@router.message(Command("services"))
@router.callback_query(lambda c: args_of(c.data)[:1] == ("bsvc_m",))
async def services_menu(event, session, user, state: FSMContext, **data):
    bid = args_of(event.data)[1] if isinstance(event, CallbackQuery) and len(args_of(event.data)) > 1 else None
    biz = await active_business(session, user, state, business_id=int(bid) if bid else None)
    services = await BusinessRepository(session).services(biz.id)
    lines = [f"🛎 <b>خدمات «{html_safe(biz.name)}»</b>", ""]
    rows = []
    for idx, s in enumerate(services, 1):
        lines.append(f"{fa_num(idx)}. {html_safe(s.title)} — {fa_num(s.duration_minutes)} دقیقه — "
                     f"{format_price(s.price, s.price_display_mode)} — "
                     f"{'✅ فعال' if s.is_active else '❌ غیرفعال'}")
        rows.append([InlineKeyboardButton(text=f"✏️ {s.title[:32]}", callback_data=cd("bsvc_edit", biz.id, s.id))])
    if not services:
        lines.append(t("no_services"))
    rows.append([InlineKeyboardButton(text=t("btn_add_service"), callback_data=cd("bsvc_add", biz.id))])
    rows.append([InlineKeyboardButton(text="🗂 دسته‌بندی خدمات", callback_data=cd("bsvc_cat", biz.id)),
                 InlineKeyboardButton(text="🔢 ترتیب خدمات", callback_data=cd("bsvc_ord", biz.id))])
    rows.append([InlineKeyboardButton(text=t("btn_back"), callback_data=cd("bm", biz.id))])
    await show(event, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bsvc_add",))
async def add_service_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    bid = int(args_of(callback.data)[1])
    biz = await active_business(session, user, state, business_id=bid)
    await state.update_data(service_business_id=biz.id, service_edit_id=None, svc={})
    await _prompt(callback, session, state, 0)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bsvc_edit",))
async def edit_service_menu_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    bid, sid = int(args[1]), int(args[2])
    await active_business(session, user, state, business_id=bid)
    service = await BusinessRepository(session).service(bid, sid)
    if not service:
        await callback.answer(t("error_validation"), show_alert=True)
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✏️ ویرایش کامل", callback_data=cd("bsvc_edit_start", bid, sid))],
        [InlineKeyboardButton(text=t("btn_toggle"), callback_data=cd("bsvc_tog", bid, sid)),
         InlineKeyboardButton(text=t("btn_delete"), callback_data=cd("bsvc_del", bid, sid))],
        [InlineKeyboardButton(text=t("btn_back"), callback_data=cd("bsvc_m", bid))],
    ])
    await show(callback, ServiceCatalog.display(service), kb)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bsvc_edit_start",))
async def edit_service_start_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    bid, sid = int(args[1]), int(args[2])
    s = await BusinessRepository(session).service(bid, sid)
    await state.update_data(
        service_business_id=bid, service_edit_id=sid,
        svc={
            "title": s.title, "description": s.description,
            "duration_minutes": s.duration_minutes, "price_display_mode": s.price_display_mode,
            "price": s.price, "buffer_after_minutes": s.buffer_after_minutes,
            "capacity": s.capacity, "online_booking": s.online_booking,
            "is_active": s.is_active, "sort_order": s.sort_order, "photo_file_id": s.photo_file_id,
        },
    )
    await _prompt(callback, session, state, 0)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("svc_pm",))
async def price_mode_cb(callback: CallbackQuery, session, state: FSMContext, **data):
    fsm = await state.get_data()
    svc = dict(fsm.get("svc", {}))
    svc["price_display_mode"] = str(args_of(callback.data)[1])
    await state.update_data(svc=svc)
    if svc["price_display_mode"] == "fixed":
        await _prompt(callback, session, state, STEPS.index(next(s for s in STEPS if s[0] == "price")))
    else:
        await _advance(callback, session, state, skip_key="price")


@router.callback_query(lambda c: args_of(c.data)[:1] == ("svc_bool",))
async def bool_cb(callback: CallbackQuery, session, state: FSMContext, **data):
    fsm = await state.get_data()
    step = int(fsm.get("step", 0))
    key = STEPS[step][0]
    svc = dict(fsm.get("svc", {}))
    svc[key] = bool(int(args_of(callback.data)[1]))
    await state.update_data(svc=svc)
    await _advance(callback, session, state)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("svc_back",))
async def back_cb(callback: CallbackQuery, session, state: FSMContext, **data):
    step = int((await state.get_data()).get("step", 0))
    await _prompt(callback, session, state, max(0, step - 1))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("svc_skip",))
async def skip_cb(callback: CallbackQuery, session, state: FSMContext, **data):
    await _advance(callback, session, state)


async def _advance(event, session, state: FSMContext, *, skip_key: str | None = None):
    fsm = await state.get_data()
    step = int(fsm.get("step", 0)) + 1
    while step < len(STEPS) and STEPS[step][0] == skip_key:
        step += 1
    if step < len(STEPS):
        await _prompt(event, session, state, step)
        return
    await _preview(event, session, state)


async def _preview(event, session, state: FSMContext):
    fsm = await state.get_data()
    svc = fsm.get("svc", {})
    text = (f"📋 <b>پیش‌نمایش خدمت</b>\n\n{ServiceCatalog.display(type('S', (), svc)())}\n\n"
            f"ظرفیت: {fa_num(svc.get('capacity', 1))} | استراحت بعد: {fa_num(svc.get('buffer_after_minutes', 0))} دقیقه")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t("btn_confirm_publish"), callback_data=cd("svc_pub"))],
        [InlineKeyboardButton(text=t("btn_edit"), callback_data=cd("bsvc_add", int(fsm["service_business_id"])))],
        [InlineKeyboardButton(text=t("btn_cancel"), callback_data=cd("cxl"))],
    ])
    await state.set_state(ServiceWizard.preview)
    await show(event, text, kb)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("svc_pub",))
async def publish_service_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    fsm = await state.get_data()
    catalog = ServiceCatalog(session, user)
    try:
        if fsm.get("service_edit_id"):
            await catalog.update(int(fsm["service_business_id"]), int(fsm["service_edit_id"]), fsm["svc"])
        else:
            await catalog.create(int(fsm["service_business_id"]), fsm["svc"])
    except DomainError as exc:
        await callback.answer(exc.user_message, show_alert=True)
        return
    await state.clear()
    await services_menu(callback, session, user, state, **data)


@router.message(StateFilter(ServiceWizard))
async def wizard_input(message: Message, session, state: FSMContext, **data):
    if await state.get_state() == ServiceWizard.category.state:
        return  # handled by service category creation handler
    fsm = await state.get_data()
    step = int(fsm.get("step", 0))
    key = STEPS[step][0]
    svc = dict(fsm.get("svc", {}))
    if key == "photo_file_id":
        if message.photo:
            svc[key] = message.photo[-1].file_id
    else:
        raw = (message.text or "").strip().translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
        if key == "price":
            if not raw.isdigit():
                await message.answer("مبلغ عددی به تومان وارد کنید:")
                return
            svc[key] = int(raw)
        elif key in INT_KEYS:
            if not raw.isdigit():
                await message.answer("عدد معتبر وارد کنید:")
                return
            svc[key] = int(raw)
        elif key == "title":
            if not raw:
                await message.answer("عنوان خدمت را وارد کنید:")
                return
            svc[key] = raw
        else:
            svc[key] = raw or None
    await state.update_data(svc=svc)
    await _advance(message, session, state)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bsvc_tog",))
async def toggle_service_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    await active_business(session, user, state, business_id=int(args[1]))
    await ServiceCatalog(session, user).toggle_active(int(args[1]), int(args[2]))
    await services_menu(callback, session, user, state, **data)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bsvc_del",))
async def delete_service_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    await active_business(session, user, state, business_id=int(args[1]))
    await ServiceCatalog(session, user).soft_delete(int(args[1]), int(args[2]))
    await callback.answer("خدمت حذف منطقی شد؛ رزروهای قبلی حفظ شدند.", show_alert=True)
    await services_menu(callback, session, user, state, **data)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bsvc_ord",))
async def reorder_menu_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    bid = int(args_of(callback.data)[1])
    biz = await active_business(session, user, state, business_id=bid)
    services = await BusinessRepository(session).services(biz.id)
    rows = [[InlineKeyboardButton(text=f"⬆️ {s.title[:30]}", callback_data=cd("bsvc_move", bid, s.id, -1)),
             InlineKeyboardButton(text="⬇️", callback_data=cd("bsvc_move", bid, s.id, 1))]
            for s in services]
    rows.append([InlineKeyboardButton(text=t("btn_back"), callback_data=cd("bsvc_m", bid))])
    await show(callback, "ترتیب نمایش خدمات را تنظیم کنید:", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bsvc_move",))
async def move_service_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    bid, sid, delta = int(args[1]), int(args[2]), int(args[3])
    services = list(await BusinessRepository(session).services(bid))
    ids = [s.id for s in services]
    idx = ids.index(sid)
    target = idx + delta
    if 0 <= target < len(ids):
        ids[idx], ids[target] = ids[target], ids[idx]
        await ServiceCatalog(session, user).reorder(bid, ids)
    await reorder_menu_cb(callback, session, user, state, **data)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bsvc_cat",))
async def service_categories_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    bid = int(args_of(callback.data)[1])
    await active_business(session, user, state, business_id=bid)
    cats = await BusinessRepository(session).service_categories(bid)
    rows = [[InlineKeyboardButton(text=f"🗑 {html_safe(c.name)}", callback_data=cd("bsvc_cat_del", bid, c.id))]
            for c in cats]
    rows.append([InlineKeyboardButton(text="➕ افزودن دسته‌بندی", callback_data=cd("bsvc_cat_add", bid))])
    rows.append([InlineKeyboardButton(text=t("btn_back"), callback_data=cd("bsvc_m", bid))])
    await show(callback, "دسته‌بندی خدمات", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bsvc_cat_add",))
async def add_service_cat_cb(callback: CallbackQuery, state: FSMContext, **data):
    await state.update_data(service_cat_business_id=int(args_of(callback.data)[1]))
    await state.set_state(ServiceWizard.category)
    await show(callback, "نام دسته‌بندی خدمت را وارد کنید:")


@router.message(StateFilter(ServiceWizard.category))
async def add_service_cat_input(message: Message, session, user, state: FSMContext, **data):
    fsm = await state.get_data()
    bid = fsm.get("service_cat_business_id")
    if not bid:
        return
    await ServiceCatalog(session, user).create_category(int(bid), message.text or "")
    await state.clear()
    await message.answer("✅ دسته‌بندی اضافه شد.")


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bsvc_cat_del",))
async def del_service_cat_cb(callback: CallbackQuery, session, user, state: FSMContext, **data):
    args = args_of(callback.data)
    await ServiceCatalog(session, user).delete_category(int(args[1]), int(args[2]))
    await service_categories_cb(callback, session, user, state, **data)
