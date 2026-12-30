"""Entry points: /start (including deep links), menus, help, profile, settings."""
from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.database.models.enums import BusinessStatus
from app.handlers.helpers import active_business, business_page_text, show
from app.keyboards.callback_data import args_of, cd
from app.keyboards.inline import admin_menu as admin_inline_menu
from app.keyboards.inline import (
    business_card,
    business_menu,
    business_selector,
    customer_menu,
    main_menu,
)
from app.keyboards.reply import admin_keyboard, business_keyboard, customer_keyboard, root_keyboard
from app.localization import t
from app.repositories import AppointmentRepository
from app.services import BusinessService, UserService
from app.services.exceptions import DomainError
from app.states import ProfileEdit
from app.utils.persian import jalali_date
from app.utils.text import html_safe

router = Router(name="common-start")


@router.message(CommandStart(deep_link=True))
async def start_deep_link(message: Message, session, user, state: FSMContext, is_super_admin: bool, **data):
    payload = message.text.split(" ", 1)[1].strip() if " " in message.text else ""
    biz_service = BusinessService(session, user)
    if payload.startswith("b_"):
        business = await biz_service.track_visit(payload[2:], user.telegram_id, user.id)
        if business is None:
            await message.answer("🔗 لینک نامعتبر یا منقضی شده است.", reply_markup=main_menu(is_super_admin))
            return
        if business.status != BusinessStatus.ACTIVE:
            await message.answer(
                "⛔ این کسب‌وکار در حال حاضر پذیرای رزرو نیست.",
                reply_markup=main_menu(is_super_admin),
            )
            return
        await state.update_data(deep_link_business_id=business.id)
        kb = business_card(
            business,
            is_favorite=bool(await AppointmentRepository(session).favorite(user.id, business.id)),
        )
        await show(message, await business_page_text(session, business), kb)
        return
    await start(message, session, user, state, is_super_admin, **data)


@router.message(CommandStart())
async def start(message: Message, session, user, state: FSMContext, is_super_admin: bool, global_settings, **data):
    await state.clear()
    welcome = global_settings.welcome_text or t("welcome", system_name=global_settings.system_name)
    photo = global_settings.welcome_photo_file_id
    if photo:
        await message.answer_photo(photo, caption=welcome, reply_markup=main_menu(is_super_admin))
    else:
        await message.answer(welcome, reply_markup=main_menu(is_super_admin))
    await message.answer("منوی سریع:", reply_markup=(
        admin_keyboard() if is_super_admin else root_keyboard(False)
    ))


@router.message(Command("menu"))
@router.message(F.text == "☰ منو")
async def menu(message: Message, session, user, state: FSMContext, is_super_admin: bool, **data):
    await state.clear()
    if is_super_admin:
        await message.answer(t("admin_menu"), reply_markup=admin_keyboard())
        await message.answer("بخش‌ها:", reply_markup=admin_inline_menu())
        return
    owned = await BusinessService(session, user).biz.by_owner(user.id)
    if owned:
        await message.answer(t("business_menu", name=owned[0].name), reply_markup=business_keyboard())
        await message.answer("بخش‌ها:", reply_markup=business_menu(owned[0]))
    else:
        await message.answer(t("main_menu"), reply_markup=customer_keyboard())
        await message.answer(t("main_menu_body"), reply_markup=main_menu(False))


@router.message(Command("help"))
@router.message(F.text == t("welcome_help"))
async def help_cmd(message: Message, global_settings, **data):
    text = global_settings.help_text or t("help_text")
    from app.keyboards.inline import back
    await message.answer(text, reply_markup=back("m", "root"))


@router.message(Command("cancel"))
@router.message(F.text == t("btn_cancel"))
async def cancel_cmd(message: Message, state: FSMContext, **data):
    await state.clear()
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
    await message.answer(t("cancelled"), reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="☰ منوی اصلی", callback_data=cd("m", "root"))]
    ]))


@router.message(Command("profile"))
@router.message(F.text == "👤 پروفایل")
async def profile_cmd(message: Message, user, **data):
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
    roles = "، ".join(r.value for r in user.role_set) or "مشتری"
    text = t("profile_body", name=html_safe(user.full_name), telegram_id=user.telegram_id,
             phone=html_safe(user.phone or "ثبت نشده"), roles=html_safe(roles),
             created_at=jalali_date(user.created_at.date()))
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t("btn_edit_profile"), callback_data=cd("pedit")),
         InlineKeyboardButton(text=t("btn_notifications"), callback_data=cd("nset"))],
        [InlineKeyboardButton(text=t("btn_back"), callback_data=cd("m", "root"))],
    ])
    await message.answer(text, reply_markup=kb)


@router.message(Command("appointments"))
@router.message(F.text == t("welcome_my_bookings"))
async def appointments_cmd(message: Message, session, user, **data):
    from app.handlers.customer.profile import render_my_bookings
    await render_my_bookings(message, session, user, scope="up", page=1)




@router.callback_query(lambda c: args_of(c.data)[:1] == ("m",))
async def navigate(callback: CallbackQuery, state: FSMContext, session, user, is_super_admin: bool, **data):
    args = args_of(callback.data)
    target = args[1] if len(args) > 1 else "root"
    await state.clear()
    if target == "admin":
        if not is_super_admin:
            await callback.answer(t("error_access"), show_alert=True)
            return
        await show(callback, t("admin_menu"), admin_inline_menu())
    elif target == "cust":
        await show(callback, t("main_menu"), customer_menu())
    else:
        await show(callback, t("main_menu"), main_menu(is_super_admin))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("cxl",))
async def cancel_flow(callback: CallbackQuery, state: FSMContext, is_super_admin: bool, **data):
    await state.clear()
    await show(callback, t("cancelled"), main_menu(is_super_admin))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("help",))
async def help_cb(callback: CallbackQuery, global_settings, **data):
    from app.keyboards.inline import back
    await show(callback, global_settings.help_text or t("help_text"), back("m", "root"))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("rules",))
async def rules_cb(callback: CallbackQuery, global_settings, **data):
    from app.keyboards.inline import back
    await show(callback, global_settings.rules_text or "قوانین عمومی سامانه: لطفاً در زمان مقرر حضور داشته باشید.", back("m", "cust"))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("nset",))
async def notif_settings_cb(callback: CallbackQuery, user, **data):
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t("notif_toggle_booking"), callback_data=cd("nset_tog", "booking"))],
        [InlineKeyboardButton(text=t("notif_toggle_marketing"), callback_data=cd("nset_tog", "marketing"))],
        [InlineKeyboardButton(text=t("btn_back"), callback_data=cd("m", "cust"))],
    ])
    text = t("notif_settings", booking="✅ فعال" if user.notification_enabled else "❌ غیرفعال",
             marketing="✅ فعال" if user.marketing_consent else "❌ غیرفعال")
    await show(callback, text, kb)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("nset_tog",))
async def notif_toggle_cb(callback: CallbackQuery, session, user, **data):
    field = args_of(callback.data)[1]
    svc = UserService(session, user)
    if field == "booking":
        await svc.toggle_notifications(user)
    else:
        await svc.toggle_marketing(user)
    await notif_settings_cb(callback, user, **data)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("pedit",))
async def profile_edit_cb(callback: CallbackQuery, state: FSMContext, **data):
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✏️ نام و نام خانوادگی", callback_data=cd("pedit_f", "name"))],
        [InlineKeyboardButton(text="📞 شماره موبایل", callback_data=cd("pedit_f", "phone"))],
        [InlineKeyboardButton(text=t("btn_back"), callback_data=cd("m", "cust"))],
    ])
    await show(callback, "اطلاعاتی که می‌خواهید ویرایش کنید:", kb)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("pedit_f",))
async def profile_edit_field_cb(callback: CallbackQuery, state: FSMContext, **data):
    field = args_of(callback.data)[1]
    await state.set_state(ProfileEdit.field)
    await state.update_data(field=field)
    prompt = t("phone_prompt") if field == "phone" else "نام و نام خانوادگی خود را وارد کنید:"
    await show(callback, prompt)


@router.message(ProfileEdit.field)
async def profile_edit_input(message: Message, state: FSMContext, session, user, **data):
    fsm_data = await state.get_data()
    if fsm_data.get("profile_business_id"):
        return  # handled by business panel wizard
    field = fsm_data.get("field")
    svc = UserService(session, user)
    try:
        if field == "phone":
            await svc.set_phone(user, message.text or "")
        else:
            parts = (message.text or "").strip().split(" ", 1)
            await svc.set_name(user, parts[0], parts[1] if len(parts) > 1 else "")
    except DomainError as exc:
        await message.answer(exc.user_message)
        return
    await state.clear()
    await profile_cmd(message, user, **data)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("bsw",))
async def switch_business(callback: CallbackQuery, session, user, state: FSMContext, **data):
    bid = args_of(callback.data)[1]
    try:
        biz = await active_business(session, user, state, business_id=bid)
    except DomainError as exc:
        await callback.answer(exc.user_message, show_alert=True)
        return
    await show(callback, t("business_menu", name=biz.name, status=biz.status.value), business_menu(biz))


@router.message(F.text == t("welcome_owner"))
async def owner_entry(message: Message, session, user, is_super_admin: bool, **data):
    owned = await BusinessService(session, user).biz.by_owner(user.id)
    if owned:
        await message.answer("🏢 کسب‌وکارهای شما:", reply_markup=business_selector(owned, owned[0].id))
        return
    from app.handlers.business.registration import start_registration
    await start_registration(message, session, user, **data)


@router.message(F.text == t("welcome_customer"))
async def customer_entry(message: Message, **data):
    await message.answer(t("main_menu"), reply_markup=customer_keyboard())
    await message.answer("منوی مشتری:", reply_markup=customer_menu())
