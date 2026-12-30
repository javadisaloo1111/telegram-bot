"""Dispatcher-level tests: commands, role gating, callback signatures, deep links, tenant isolation."""
from __future__ import annotations

from datetime import UTC, datetime

import pytest
from aiogram import Dispatcher
from aiogram.types import CallbackQuery, Chat, Message, Update
from aiogram.types import User as TgUser

from app.keyboards.callback_data import cd


def tg_message(text: str, telegram_id: int, message_id: int = 1) -> Message:
    return Message(
        message_id=message_id, date=datetime.now(UTC),
        chat=Chat(id=telegram_id, type="private"),
        from_user=TgUser(id=telegram_id, is_bot=False, first_name="User"),
        text=text,
    )


def tg_callback(data: str, telegram_id: int, message_id: int = 10) -> CallbackQuery:
    msg = tg_message("menu", telegram_id, message_id)
    return CallbackQuery(
        id="cb1", from_user=msg.from_user, chat_instance="ci",
        message=msg, data=data,
    )


async def _dispatch(dp: Dispatcher, bot, event, message_id: int = 1):
    if isinstance(event, CallbackQuery):
        update = Update(update_id=message_id, callback_query=event)
    else:
        update = Update(update_id=message_id, message=event)
    await dp.feed_update(bot, update)


@pytest.mark.asyncio
async def test_admin_commands_rejected_for_non_admin(dp, fake_bot, seeded):
    dp = dp
    await _dispatch(dp, fake_bot, tg_message("/admin", seeded["cust1"].telegram_id), 1)
    assert any("دسترسی" in m["text"] for m in fake_bot.messages)
    assert not any("مدیریت کل" in m["text"] for m in fake_bot.messages)


@pytest.mark.asyncio
async def test_admin_can_open_panel_and_dashboard(dp, fake_bot, seeded):
    dp = dp
    admin_id = seeded["admin"].telegram_id
    await _dispatch(dp, fake_bot, tg_message("/start", admin_id), 2)
    assert any("مدیر" in m["text"] or "خوش آمدید" in m["text"] for m in fake_bot.messages)
    fake_bot.messages.clear()
    await _dispatch(dp, fake_bot, tg_message("/admin", admin_id), 3)
    assert any("مدیریت" in m["text"] or "آمار" in m["text"] for m in fake_bot.messages)


@pytest.mark.asyncio
async def test_forged_callback_is_rejected(dp, fake_bot, seeded):
    dp = dp
    owner_id = seeded["owner"].telegram_id
    await _dispatch(dp, fake_bot, tg_callback("admin_root", owner_id), 4)
    assert any("معتبر" in a for a in fake_bot.callback_answers)


@pytest.mark.asyncio
async def test_deep_link_tracks_visit_and_opens_tenant(db, dp, fake_bot, seeded):
    from app.repositories import BusinessRepository
    biz = seeded["business"]
    owner = seeded["owner"]
    # Create link via service in a dedicated session
    async with db.session() as s:
        from app.database.models import User
        from app.services import BusinessService as BS
        owner_db = await s.get(User, owner.id)
        link = await BS(s, owner_db).ensure_public_link(biz)
        token = link.token
        link_id = link.id
        await s.commit()

    dp = dp
    cust_id = seeded["cust2"].telegram_id
    await _dispatch(dp, fake_bot, tg_message(f"/start b_{token}", cust_id), 5)
    assert any("آرایشگاه ستاره" in m["text"] for m in fake_bot.messages)
    async with db.session() as s:
        stats = await BusinessRepository(s).link_stats(biz.id, link_id)
    assert stats["visits"] >= 1


@pytest.mark.asyncio
async def test_owner_cannot_open_other_business_panel(db, dp, fake_bot, seeded):
    from app.database.models import BusinessStatus
    from app.services import BusinessService, UserService
    async with db.session() as s:
        owner2, _ = await UserService(s).register_from_telegram(555555, first_name="OtherOwner")
        b2 = await BusinessService(s, owner2).complete_registration(owner2, {
            "name": "سالن other", "owner_name": "مالک دوم", "phone": "09121112222",
            "category_id": seeded["category"].id,
        })
        await BusinessService(s, seeded["admin"]).set_status(b2.id, BusinessStatus.ACTIVE)
        await s.commit()
        other_id = b2.id

    dp = dp
    owner1_id = seeded["owner"].telegram_id
    forged = cd("bdash", other_id)
    await _dispatch(dp, fake_bot, tg_callback(forged, owner1_id), 6)
    joined = " ".join(m["text"] for m in fake_bot.messages) + " ".join(fake_bot.callback_answers)
    assert "سالن other" not in joined
    assert "دسترسی" in joined
