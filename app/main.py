"""Application entrypoint: polling / webhook, scheduler, middleware wiring, graceful shutdown."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.base import BaseStorage
from aiogram.types import BotCommand, BotCommandScopeChat, BotCommandScopeDefault
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiohttp import web

from app.background import build_scheduler
from app.cache import Cache
from app.config import get_settings
from app.database import Database
from app.handlers import setup_handlers
from app.logging_config import configure_logging
from app.middlewares import (
    CallbackSignatureMiddleware,
    DatabaseMiddleware,
    ErrorMiddleware,
    RateLimitMiddleware,
    UserMiddleware,
)
from app.services import BusinessService, SettingsService
from app.storage import build_storage

logger = logging.getLogger(__name__)

PUBLIC_COMMANDS = [
    BotCommand(command="start", description="شروع"),
    BotCommand(command="menu", description="منوی اصلی"),
    BotCommand(command="help", description="راهنما"),
    BotCommand(command="cancel", description="لغو عملیات جاری"),
    BotCommand(command="profile", description="پروفایل من"),
    BotCommand(command="appointments", description="رزروهای من"),
    BotCommand(command="support", description="پشتیبانی"),
    BotCommand(command="newbusiness", description="ثبت کسب‌وکار"),
    BotCommand(command="business", description="پنل کسب‌وکار"),
    BotCommand(command="bookings", description="مدیریت رزروها"),
    BotCommand(command="schedule", description="برنامه کاری"),
    BotCommand(command="services", description="مدیریت خدمات"),
]
ADMIN_COMMANDS = [
    BotCommand(command="admin", description="پنل مدیریت کل"),
    BotCommand(command="stats", description="آمار سامانه"),
    BotCommand(command="users", description="مدیریت کاربران"),
    BotCommand(command="businesses", description="مدیریت کسب‌وکارها"),
    BotCommand(command="allbookings", description="تمام رزروها"),
    BotCommand(command="settings", description="تنظیمات"),
    BotCommand(command="broadcast", description="پیام همگانی"),
    BotCommand(command="logs", description="گزارش خطاها"),
]


def build_dispatcher(db: Database, cache: Cache, storage: BaseStorage) -> Dispatcher:
    dp = Dispatcher(storage=storage)
    dp.update.outer_middleware(ErrorMiddleware(db))
    dp.update.outer_middleware(DatabaseMiddleware(db))
    dp.update.outer_middleware(UserMiddleware())
    dp.update.outer_middleware(RateLimitMiddleware(cache))
    dp.update.outer_middleware(CallbackSignatureMiddleware())
    setup_handlers(dp)
    return dp


async def bootstrap(db: Database, bot: Bot) -> None:
    """Seed defaults and synchronize the real bot username into settings runtime."""
    settings = get_settings()
    async with db.session() as session:
        await SettingsService(session).get()
        created = await BusinessService(session).seed_categories()
        if created:
            logger.info("Seeded %s business categories", created)

    me = await bot.get_me()
    if settings.bot_username != me.username:
        # Use the real username returned by Telegram API for deep links
        import os
        os.environ["BOT_USERNAME"] = me.username or ""
        get_settings.cache_clear()

    try:
        await bot.set_my_commands(PUBLIC_COMMANDS, scope=BotCommandScopeDefault())
        for admin_id in settings.admin_ids:
            await bot.set_my_commands(PUBLIC_COMMANDS + ADMIN_COMMANDS,
                                      scope=BotCommandScopeChat(chat_id=admin_id))
    except Exception as exc:
        logger.warning("Could not set bot commands: %s", exc)


async def _webhook_server(dp: Dispatcher, bot: Bot):
    settings = get_settings()
    app = web.Application()
    app["bot"] = bot
    SimpleRequestHandler(dispatcher=dp, bot=bot, secret_token=settings.webhook_secret).register(app, path="/webhook")
    setup_application(app, dp, bot=bot)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, settings.webhook_host, settings.webhook_port)
    await site.start()
    return runner


@asynccontextmanager
async def lifespan():
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_dir)
    db = Database(settings.async_database_url)
    cache = Cache(settings.redis_url)
    await cache.connect()
    storage = await build_storage()
    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML, link_preview_is_disabled=True),
    )
    dp = build_dispatcher(db, cache, storage)
    await bootstrap(db, bot)
    scheduler = build_scheduler(db, bot)
    scheduler.start()
    runner = None
    try:
        if settings.delivery_mode == "webhook":
            if not settings.webhook_url:
                raise RuntimeError("WEBHOOK_URL is required when DELIVERY_MODE=webhook")
            await bot.set_webhook(
                url=f"{settings.webhook_url.rstrip('/')}/webhook",
                secret_token=settings.webhook_secret or None,
                drop_pending_updates=True,
            )
            runner = await _webhook_server(dp, bot)
            logger.info("Webhook mode listening on %s:%s", settings.webhook_host, settings.webhook_port)
        else:
            await bot.delete_webhook(drop_pending_updates=True)
            logger.info("Long polling started")
        yield dp, bot, db, cache
        if settings.delivery_mode == "polling":
            await dp.stop_polling()
    finally:
        scheduler.shutdown(wait=False)
        if runner:
            await runner.cleanup()
        await cache.close()
        with suppress(Exception):
            await storage.close()
        await bot.session.close()
        await db.dispose()


async def main() -> None:
    async with lifespan() as (dp, *_):
        if get_settings().delivery_mode == "polling":
            await dp.start_polling(dp.bot, allowed_updates=dp.resolve_used_update_types())
        else:
            await asyncio.Event().wait()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Graceful shutdown complete")
