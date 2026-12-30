"""Redis cache / rate limiter with a safe in-memory fallback for local dev & tests."""
from __future__ import annotations

import asyncio
import time
from typing import Any

import redis.asyncio as aioredis

from app.config import get_settings


class Cache:
    def __init__(self, url: str | None = None) -> None:
        self.url = url or get_settings().redis_url
        self._redis: aioredis.Redis | None = None
        self._memory: dict[str, tuple[float, Any]] = {}
        self._lock = asyncio.Lock()
        self.backend = "memory"

    async def connect(self) -> None:
        try:
            client = aioredis.from_url(self.url, decode_responses=True, socket_timeout=2)
            await client.ping()
            self._redis = client
            self.backend = "redis"
        except Exception:
            self._redis = None
            self.backend = "memory"

    async def close(self) -> None:
        if self._redis:
            await self._redis.aclose()
            self._redis = None

    async def get(self, key: str) -> Any:
        if self._redis:
            return await self._redis.get(key)
        item = self._memory.get(key)
        if item and item[0] > time.monotonic():
            return item[1]
        self._memory.pop(key, None)
        return None

    async def set(self, key: str, value: Any, ttl: int = 60) -> None:
        if self._redis:
            await self._redis.setex(key, ttl, value)
            return
        self._memory[key] = (time.monotonic() + ttl, str(value))

    async def delete(self, key: str) -> None:
        if self._redis:
            await self._redis.delete(key)
        else:
            self._memory.pop(key, None)

    async def rate_limit(self, key: str, *, max_calls: int, window: float) -> bool:
        """Sliding-window counter. Returns True if allowed, False if exceeded."""
        if self._redis:
            now = time.time()
            pipe = self._redis.pipeline()
            pipe.zremrangebyscore(key, 0, now - window)
            pipe.zadd(key, {f"{now:.6f}-{id(object())}": now})
            pipe.zcard(key)
            pipe.expire(key, int(window) + 1)
            _, _, count, _ = await pipe.execute()
            return int(count) <= max_calls
        async with self._lock:
            now = time.monotonic()
            hits = [t for t in self._memory.get(key, (0, []))[1] if t > now - window]
            if len(hits) >= max_calls:
                self._memory[key] = (now + window, hits)
                return False
            hits.append(now)
            self._memory[key] = (now + window, hits)
            return True
