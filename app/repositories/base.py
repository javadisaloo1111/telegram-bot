"""Base async repository with PostgreSQL row-lock / advisory-lock helpers."""
from __future__ import annotations

import hashlib
from typing import Any, Generic, TypeVar

from sqlalchemy import Select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.base import Base

T = TypeVar("T", bound=Base)


def advisory_key(*parts: Any) -> int:
    """Deterministic signed 32-bit key for pg_advisory_xact_lock."""
    digest = hashlib.blake2b("|".join(map(str, parts)).encode(), digest_size=4).digest()
    return int.from_bytes(digest, "big", signed=True)


class BaseRepository(Generic[T]):
    model: type[T]

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    @property
    def is_postgres(self) -> bool:
        return self.session.bind is not None and self.session.bind.dialect.name == "postgresql"

    async def get(self, pk: Any, *, lock: bool = False) -> T | None:
        stmt = self.model.__table__.select().where(self.model.__table__.c.id == pk)
        if lock and self.is_postgres:
            stmt = stmt.with_for_update()
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def add(self, obj: T) -> T:
        self.session.add(obj)
        await self.session.flush()
        return obj

    async def delete(self, obj: T) -> None:
        await self.session.delete(obj)
        await self.session.flush()

    async def advisory_lock(self, *keys: Any) -> None:
        """Serialize critical sections across processes on PostgreSQL.
        On SQLite (tests / local dev) this is a no-op; BookingService uses an
        in-process asyncio lock keyed by business_id as an additional guard.
        """
        if not self.is_postgres:
            return
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(:key)"), {"key": advisory_key(*keys)}
        )

    async def execute(self, stmt: Select) -> Any:
        return await self.session.execute(stmt)
