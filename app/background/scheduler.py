"""APScheduler-based background worker with graceful start/stop."""
from __future__ import annotations

import logging

from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.background import jobs
from app.database import Database

logger = logging.getLogger(__name__)


def build_scheduler(db: Database, bot: Bot) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone="UTC")

    async def safe(name, func, *args):
        try:
            await func(*args)
        except Exception:
            logger.exception("Background job %s failed", name)

    scheduler.add_job(safe, "interval", seconds=60, args=["reminders", jobs.run_reminders_once, db, bot],
                      id="reminders", max_instances=1, coalesce=True)
    scheduler.add_job(safe, "interval", seconds=60, args=["holds", jobs.run_holds_and_waitlist_once, db, bot],
                      id="holds", max_instances=1, coalesce=True)
    scheduler.add_job(safe, "interval", seconds=30, args=["notifications", jobs.run_notifications_once, db, bot],
                      id="notifications", max_instances=1, coalesce=True)
    scheduler.add_job(safe, "interval", seconds=20, args=["broadcasts", jobs.run_broadcasts_once, db, bot],
                      id="broadcasts", max_instances=1, coalesce=True)
    scheduler.add_job(safe, "interval", minutes=1, args=["digests", jobs.run_daily_digests_once, db, bot],
                      id="digests", max_instances=1, coalesce=True)
    scheduler.add_job(safe, "interval", minutes=10, args=["expire_appointments", jobs.run_expire_appointments_once, db],
                      id="expire_appointments", max_instances=1, coalesce=True)
    return scheduler
