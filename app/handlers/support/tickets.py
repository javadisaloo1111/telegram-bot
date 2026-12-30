"""In-bot support ticketing for users and super admin reply/close workflows."""
from __future__ import annotations

from aiogram import Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.database.models.enums import SenderRole, TicketCategory, TicketStatus
from app.handlers.helpers import show
from app.keyboards.callback_data import args_of, cd
from app.keyboards.inline import support_categories
from app.localization import t
from app.repositories import SupportRepository, UserRepository
from app.services import SupportService
from app.services.exceptions import DomainError
from app.states import SupportFlow
from app.utils.pagination import paginate
from app.utils.persian import fa_num, jalali_datetime
from app.utils.text import html_safe

router = Router(name="support-tickets")


@router.callback_query(lambda c: args_of(c.data)[:1] == ("sup",))
async def support_menu_cb(callback: CallbackQuery, **data):
    await show(callback, t("support_menu"), support_categories())


@router.callback_query(lambda c: args_of(c.data)[:1] == ("sup_new",))
async def new_ticket_cb(callback: CallbackQuery, state: FSMContext, **data):
    category = TicketCategory(str(args_of(callback.data)[1]))
    await state.update_data(ticket_category=category.value)
    await state.set_state(SupportFlow.message)
    await show(callback, t("support_prompt") + "\n\nمتن یا تصویر پیام را ارسال کنید (/cancel برای لغو).")


@router.message(StateFilter(SupportFlow.message))
async def ticket_message_input(message: Message, session, user, state: FSMContext, **data):
    fsm = await state.get_data()
    category = TicketCategory(fsm["ticket_category"])
    photo = message.photo[-1].file_id if message.photo else None
    try:
        ticket = await SupportService(session, user).create_ticket(
            user, category, message.caption or message.text or "", photo_file_id=photo
        )
    except DomainError as exc:
        await message.answer(exc.user_message)
        return
    await state.clear()
    await message.answer(t("support_created", ticket=fa_num(ticket.id)))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("sup_my",))
async def my_tickets_cb(callback: CallbackQuery, session, user, **data):
    page = int(args_of(callback.data)[1]) if len(args_of(callback.data)) > 1 else 1
    tickets = await SupportRepository(session).tickets(user_id=user.id, limit=1000)
    pg = paginate(tickets, page, per_page=8)
    rows = [[InlineKeyboardButton(
        text=f"#{t.id} {t.category.value} — {t.status.value}",
        callback_data=cd("sup_tick", t.id))] for t in pg.items]
    rows.append([InlineKeyboardButton(text=t("btn_back"), callback_data=cd("sup"))])
    await show(callback, t("support_tickets_empty") if not tickets else "🎫 درخواست‌های پشتیبانی شما",
               InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("sup_tick",))
async def ticket_detail_cb(callback: CallbackQuery, session, user, is_super_admin: bool, **data):
    tid = int(args_of(callback.data)[1])
    ticket = await SupportRepository(session).by_id(tid)
    if not ticket:
        await callback.answer(t("error_validation"), show_alert=True)
        return
    if not is_super_admin and ticket.user_id != user.id:
        await callback.answer(t("error_access"), show_alert=True)
        return
    lines = [f"🎫 <b>درخواست پشتیبانی #{fa_num(ticket.id)}</b>",
             f"موضوع: {t('support_subjects').get(ticket.category.value, ticket.category.value)}",
             f"وضعیت: {t('support_status_' + ticket.status.value)}",
             f"ایجاد: {jalali_datetime(ticket.created_at)}", ""]
    for msg in ticket.messages:
        sender = "مدیر سامانه" if msg.sender_role == SenderRole.SUPER_ADMIN else "شما" if msg.sender_user_id == user.id else "کاربر"
        lines.append(f"👤 <b>{sender}</b> ({jalali_datetime(msg.created_at)}):\n{html_safe(msg.text or '[تصویر]')}")
    rows = []
    if ticket.status != TicketStatus.CLOSED or is_super_admin:
        rows.append([InlineKeyboardButton(text=t("btn_reply_ticket"), callback_data=cd("sup_reply", tid))])
    if is_super_admin:
        rows.append([InlineKeyboardButton(text=t("btn_close_ticket"), callback_data=cd("sup_close", tid))])
    rows.append([InlineKeyboardButton(text=t("btn_back"), callback_data=cd("asup", "open", 1) if is_super_admin
                                      else cd("sup_my", 1))])
    await show(callback, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(lambda c: args_of(c.data)[:1] == ("sup_reply",))
async def ticket_reply_cb(callback: CallbackQuery, state: FSMContext, **data):
    tid = int(args_of(callback.data)[1])
    await state.update_data(reply_ticket_id=tid)
    await state.set_state(SupportFlow.reply)
    await show(callback, "پاسخ خود را ارسال کنید (متن یا تصویر):")


@router.message(StateFilter(SupportFlow.reply))
async def ticket_reply_input(message: Message, session, user, state: FSMContext, **data):
    tid = (await state.get_data()).get("reply_ticket_id")
    if not tid:
        return
    photo = message.photo[-1].file_id if message.photo else None
    try:
        await SupportService(session, user).reply(
            int(tid), user, message.caption or message.text or "", photo_file_id=photo
        )
    except DomainError as exc:
        await message.answer(exc.user_message)
        return
    await state.clear()
    await message.answer("✅ پاسخ ثبت و ارسال شد.")


@router.callback_query(lambda c: args_of(c.data)[:1] == ("sup_close",))
async def ticket_close_cb(callback: CallbackQuery, session, user, **data):
    tid = int(args_of(callback.data)[1])
    await SupportService(session, user).close(tid, user)
    await ticket_detail_cb(callback, session, user, True, **data)


@router.callback_query(lambda c: args_of(c.data)[:1] == ("asup",))
async def admin_tickets_cb(callback: CallbackQuery, session, user, **data):
    args = args_of(callback.data)
    status_key = str(args[1]) if len(args) > 1 else "open"
    page = int(args[2]) if len(args) > 2 else 1
    status = None if status_key == "all" else TicketStatus(status_key)
    tickets = await SupportRepository(session).tickets(status=status, limit=1000)
    pg = paginate(tickets, page, per_page=8)
    rows = []
    for tk in pg.items:
        author = await UserRepository(session).by_id(tk.user_id)
        rows.append([InlineKeyboardButton(
            text=f"#{tk.id} {author.full_name if author else '—'} — {tk.category.value} ({tk.status.value})",
            callback_data=cd("sup_tick", tk.id))])
    rows.append([
        InlineKeyboardButton(text="🟡 باز", callback_data=cd("asup", "open", 1)),
        InlineKeyboardButton(text="🟢 پاسخ‌شده", callback_data=cd("asup", "answered", 1)),
        InlineKeyboardButton(text="⚪ بسته", callback_data=cd("asup", "closed", 1)),
        InlineKeyboardButton(text="همه", callback_data=cd("asup", "all", 1)),
    ])
    rows.append([InlineKeyboardButton(text=t("btn_back"), callback_data=cd("am"))])
    await show(callback, f"🆘 <b>درخواست‌های پشتیبانی</b> ({fa_num(len(tickets))})",
               InlineKeyboardMarkup(inline_keyboard=rows))
