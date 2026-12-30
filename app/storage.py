"""FSM storage: Redis for restart-safe production state, Memory for testing."""
from __future__ import annotations

import logging

import redis.asyncio as aioredis
from aiogram.fsm.storage.base import BaseStorage
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.storage.redis import RedisStorage

from app.config import get_settings

logger = logging.getLogger(__name__)


async def build_storage() -> BaseStorage:
    settings = get_settings()
    if settings.environment == "testing":
        return MemoryStorage()
    try:
        client = aioredis.from_url(settings.redis_url, socket_timeout=2)
        await client.ping()
        return RedisStorage(redis=client)
    except Exception as exc:
        if settings.is_production:
            raise RuntimeError("Redis is required in production for FSM persistence") from exc
        logger.warning("Redis unavailable (%s); using in-memory FSM storage for development", exc)
        return MemoryStorage()
