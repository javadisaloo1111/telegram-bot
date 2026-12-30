"""Test fixtures: isolated SQLite database, real services, fake Telegram bot."""
from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Chat, Message, Update
from aiogram.types import User as TgUser

import app.database.models  # noqa: F401
from app.cache import Cache
from app.database import Base, Database
from app.database.models.enums import BusinessStatus
from app.services import (
    BusinessService,
    ScheduleService,
    ServiceCatalog,
    UserService,
)
from app.utils.persian import to_local

os.environ.setdefault("BOT_USERNAME", "TestBookingBot")
os.environ.setdefault("SECRET_KEY", "test-secret-key-with-at-least-32-characters-long")
os.environ.setdefault("SUPER_ADMIN_IDS", "100001")
os.environ.setdefault("ENVIRONMENT", "testing")
from app.config import get_settings  # noqa: E402

get_settings.cache_clear()


@pytest.fixture
async def db(tmp_path):
    url = f"sqlite+aiosqlite:///{tmp_path / 'test.sqlite3'}"
    database = Database(url)
    async with database.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield database
    await database.dispose()


@pytest.fixture
async def session(db: Database):
    async with db.session() as s:
        yield s


@pytest.fixture
def cache() -> Cache:
    return Cache("redis://127.0.0.1:1/0")  # forces in-memory fallback in tests


@pytest.fixture
def storage() -> MemoryStorage:
    return MemoryStorage()


class FakeBot:
    """Bot stub capturing outgoing messages for handler & broadcast tests."""

    def __init__(self) -> None:
        self.messages: list[dict[str, Any]] = []
        self.photos: list[dict[str, Any]] = []
        self.documents: list[dict[str, Any]] = []
        self.callback_answers: list[str] = []
        self.id = 999
        self.me = type("Me", (), {"username": "TestBookingBot", "id": 999})()

    async def send_message(self, chat_id, text, **kwargs):
        self.messages.append({"chat_id": chat_id, "text": text, **kwargs})
        return type("Msg", (), {"message_id": len(self.messages)})()

    async def send_photo(self, chat_id, photo, **kwargs):
        self.photos.append({"chat_id": chat_id, "photo": photo, **kwargs})
        return type("Msg", (), {"message_id": len(self.photos)})()

    async def send_document(self, chat_id, document, **kwargs):
        self.documents.append({"chat_id": chat_id, "document": document, **kwargs})
        return type("Msg", (), {"message_id": len(self.documents)})()

    async def send_video(self, chat_id, video, **kwargs):
        self.documents.append({"chat_id": chat_id, "video": video, **kwargs})
        return type("Msg", (), {"message_id": len(self.documents)})()

    async def answer_callback_query(self, callback_query_id, text=None, **kwargs):
        self.callback_answers.append(text or "")
        return True

    async def edit_message_text(self, chat_id, message_id, text, **kwargs):
        self.messages.append({"chat_id": chat_id, "text": text, "edited": True, **kwargs})
        return type("Msg", (), {"message_id": message_id})()

    async def edit_message_caption(self, **kwargs):
        return True

    async def answer_photo(self, chat_id, photo, **kwargs):
        self.photos.append({"chat_id": chat_id, "photo": photo, **kwargs})
        return type("Msg", (), {"message_id": len(self.photos), "text": None})()

    async def __call__(self, method):
        name = type(method).__name__
        payload = method.model_dump(exclude_none=True)
        if name == "SendMessage":
            return await self.send_message(
                payload["chat_id"], payload["text"],
                reply_markup=payload.get("reply_markup"),
                parse_mode=payload.get("parse_mode"),
            )
        if name == "AnswerCallbackQuery":
            return await self.answer_callback_query(
                payload["callback_query_id"], payload.get("text"),
                show_alert=payload.get("show_alert"),
            )
        if name == "EditMessageText":
            return await self.edit_message_text(
                payload["chat_id"], payload["message_id"], payload["text"],
                reply_markup=payload.get("reply_markup"),
            )
        if name == "SendPhoto":
            return await self.answer_photo(
                payload["chat_id"], payload["photo"], caption=payload.get("caption"),
                reply_markup=payload.get("reply_markup"),
            )
        if name == "SendDocument":
            return await self.send_document(
                payload["chat_id"], payload["document"], caption=payload.get("caption"),
                reply_markup=payload.get("reply_markup"),
            )
        if name == "DeleteMessage":
            return True
        raise NotImplementedError(f"FakeBot method {name}")

    async def get_me(self):
        return self.me

    async def set_my_commands(self, *args, **kwargs):
        return True

    async def delete_message(self, *args, **kwargs):
        return True

    async def delete_webhook(self, *args, **kwargs):
        return True

    async def set_webhook(self, *args, **kwargs):
        return True


@pytest.fixture
def fake_bot() -> FakeBot:
    return FakeBot()


def make_message(text: str, telegram_id: int = 100001, *, username: str | None = None,
                 first_name: str = "Test", message_id: int = 1) -> Message:
    user = TgUser(id=telegram_id, is_bot=False, first_name=first_name, username=username)
    return Message(
        message_id=message_id, date=datetime.now(UTC),
        chat=Chat(id=telegram_id, type="private"), from_user=user, text=text,
    )


def make_update(message: Message) -> Update:
    return Update(update_id=message.message_id, message=message)


@pytest.fixture
async def seeded(session):
    """Create super admin, business owner, two customers, an active business, service and schedule."""
    us = UserService(session)
    admin, _ = await us.register_from_telegram(100001, first_name="SuperAdmin")
    owner, _ = await us.register_from_telegram(200002, first_name="Owner")
    cust1, _ = await us.register_from_telegram(300003, first_name="Ali")
    cust2, _ = await us.register_from_telegram(400004, first_name="Sara")
    bs = BusinessService(session, owner)
    await bs.seed_categories()
    cats = await bs.categories()
    biz = await bs.complete_registration(owner, {
        "name": "آرایشگاه ستاره", "owner_name": "رضا", "phone": "09123456789",
        "category_id": cats[0].id, "address": "تهران، ولیعصر", "city": "تهران",
        "booking_rules": "لغو تا ۲ ساعت قبل",
    })
    await BusinessService(session, admin).set_status(biz.id, BusinessStatus.ACTIVE)
    service = await ServiceCatalog(session, owner).create(biz.id, {
        "title": "اصلاح مو", "duration_minutes": 30, "price": 150000, "capacity": 1,
    })
    target_day = (to_local(datetime.now(UTC), "Asia/Tehran") + timedelta(days=2)).date()
    wd = (target_day.weekday() + 2) % 7
    await ScheduleService(session, owner).set_weekday(
        biz.id, wd, is_active=True,
        intervals=[{"start": "09:00", "end": "12:00", "capacity": 1}],
        slot_interval_minutes=30,
    )
    for u in (admin, owner, cust1, cust2):
        u.marketing_consent = True
    await session.commit()
    return {
        "admin": admin, "owner": owner, "cust1": cust1, "cust2": cust2,
        "business": biz, "service": service, "day": target_day,
        "category": cats[0],
    }


@pytest.fixture
def dp(db: Database, cache: Cache, storage: MemoryStorage):
    """Fresh dispatcher with detached singleton routers, sharing the test DB/cache."""
    from app.handlers import business, common, customer, superadmin, support
    from app.main import build_dispatcher
    for pkg in (common, customer, business, superadmin, support):
        for modname in pkg.__all__:
            mod = getattr(pkg, modname)
            mod.router._parent_router = None
    return build_dispatcher(db, cache, storage)
